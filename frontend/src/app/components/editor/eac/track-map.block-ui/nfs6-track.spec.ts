import { findTrackMapAdapter } from './track-map-adapters';
import {
  NFS6_FOG_SCALE,
  nfs6FogDensity,
  nfs6FogFactor,
  nfs6TrackPixel,
  nfs6TrackRenderOrder,
} from '../../../../../nfs-three-lib/nfs6-track-shading';
import {
  Nfs6ChainGraph,
  nfs6ChainGraph,
  Nfs6ChainFloors,
  nfs6ChainNode,
  nfs6DrawnChunks,
  nfs6FloorHolds,
} from '../../../../../nfs-three-lib/nfs6-track-map-entity';
import {
  Nfs6AiPathsFile,
  NFS6_ROUTE_TEXTS,
  NFS6_TRACK_ADAPTER,
  Nfs6LayoutExtra,
  Nfs6RouteFile,
  nfs6LoadLayout,
  nfs6SpeedColor,
} from './nfs6-track';
import { layoutExtra } from './track-export-files';
import { SpatialHandle } from '../../common/spatial-edit/spatial-edit.types';
import { Nfs6AimPointComponent } from './nfs6-aim-point/nfs6-aim-point.component';
import { Nfs6PolygonPropertiesComponent } from './nfs6-polygon-properties/nfs6-polygon-properties.component';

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
  compartments: [1, 2, 3],
};

// every path of aipaths.dat: two road paths (the route's first, a shortcut) and a flight path
const AI_PATHS: Nfs6AiPathsFile = {
  roads: [
    {
      name: 'AI_route0',
      type: 1,
      points: [
        [0, 0, 5],
        [100, 0, 5],
      ],
      edges: [
        [
          [0, 10, 5],
          [100, 10, 5],
        ],
        [
          [0, -10, 5],
          [100, -10, 5],
        ],
      ],
      aim: [
        [0, 3, 5],
        [100, -4, 5],
      ],
      speeds: [30, 60],
    },
    {
      name: 'AI_short1',
      type: 2,
      points: [
        [0, 0, 5],
        [0, 50, 5],
      ],
      edges: [],
      aim: [
        [0, 0, 5],
        [0, 50, 5],
      ],
      speeds: [45, 45],
    },
  ],
  helicopter: [
    {
      name: 'Heli0',
      points: [
        [0, 0, 80],
        [50, 0, 80],
      ],
    },
  ],
};

const FILES: { [name: string]: any } = {
  'terrain_chunks.json': [{ x: 50, y: 5, z: 0 }],
  'race_route.json': ROUTE,
  'ai_paths.json': AI_PATHS,
  'race_ground.json': {
    edges: [[0, 0, 2, 10, 0, 2]],
    chain: [0, 0],
    floors: {
      0: [
        [0, 0, 10, 0],
        [10, 0, 0, 10],
        [0, 10, 0, 0],
      ],
    },
  },
};

describe('NFS Hot Pursuit 2 PC level', () => {
  beforeEach(() => {
    spyOn(window, 'fetch').and.callFake(async (path: any) => {
      const name = String(path).split('/').pop()!;
      return new Response(JSON.stringify(FILES[name]), { status: FILES[name] ? 200 : 404 });
    });
  });

  it('is the adapter of the NFS6 AI paths', () => {
    const adapter = findTrackMapAdapter('Nfs6AiPaths__RouteSpatialEditable__SpatialEditable__DeclarativeCompoundBlock');
    expect(adapter).toBe(NFS6_TRACK_ADAPTER);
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
      ['ai_paths', false],
      ['ai_path_edges', true],
      ['ai_racing_line', false],
      ['ai_speed', true],
      ['helicopter', true],
      ['route', false],
      ['route_markers', false],
      ['route_markers_backward', true],
      ['off_ground', false],
      ['ground', true],
    ]);
    // every road path, the route's too, y up; the drivable areas' edges; the flight paths
    expect(overlays[0].lines.map(l => l.points.length)).toEqual([2, 2]);
    expect(overlays[0].lines[1].points[1]).toEqual({ x: 0, y: 5, z: 50 });
    expect(overlays[1].lines.length).toBe(2);
    // the racing line, and the road paths coloured by their wanted speeds: slowest blue, fastest red
    expect(overlays[2].lines[0].points[0]).toEqual({ x: 0, y: 5, z: 3 });
    expect(overlays[3].pointColors?.[0]).toEqual([nfs6SpeedColor(30, 30, 60), nfs6SpeedColor(60, 30, 60)]);
    expect(overlays[3].pointColors?.[0][0]).toBe(0x1a1aff);
    expect(overlays[4].lines[0].points[1]).toEqual({ x: 50, y: 80, z: 0 });
    // a grid place and the line
    expect(overlays[6].lines.length).toBe(2);
    expect(overlays[9].lines[0].points[1]).toEqual({ x: 10, y: 2, z: 0 });
    // the chain's floors: the game's compartments at the camera's node
    expect(layoutExtra<Nfs6LayoutExtra>(layout)?.chain?.chain).toEqual([0, 0]);
    expect(NFS6_TRACK_ADAPTER.chunkGraph!([], layout)).toBeInstanceOf(Nfs6ChainGraph);
    expect(NFS6_TRACK_ADAPTER.chunkGraph!([], layout, true)).not.toBeInstanceOf(Nfs6ChainGraph);
    const info = NFS6_TRACK_ADAPTER.route!(layout);
    expect([info?.race, info?.closed, info?.offGround]).toEqual([0, true, [2]]);
    expect(info?.texts).toBe(NFS6_ROUTE_TEXTS);
  });

  it("shows a selected path point's data and its path's", () => {
    const data = { road_paths: { paths: [{ name: 'AI_center100' }] }, helicopter_paths: { paths: [{ name: 'H1' }] } };
    expect(NFS6_TRACK_ADAPTER.handlePanels!(data, 'path_point', '0/7')).toEqual([
      { title: 'AI_center100 point 7', path: 'road_paths/paths/0/points/7' },
      { title: 'AI_center100', path: 'road_paths/paths/0', fields: ['name', 'path_type'] },
    ]);
    expect(NFS6_TRACK_ADAPTER.handlePanels!(data, 'flight_point', '0/2')![1]).toEqual({
      title: 'H1',
      path: 'helicopter_paths/paths/0',
      fields: ['name'],
    });
    // the other kinds: their handles' data paths
    expect(NFS6_TRACK_ADAPTER.handlePanels!(data, 'prop', '3')).toBeNull();
  });

  it('shows a selected racing line point as a road point', () => {
    const data = { road_paths: { paths: [{ name: 'AI_center100' }] } };
    expect(NFS6_TRACK_ADAPTER.handlePanels!(data, 'aim_point', '0/7')).toEqual(
      NFS6_TRACK_ADAPTER.handlePanels!(data, 'path_point', '0/7'),
    );
    expect(NFS6_TRACK_ADAPTER.handleComponent!('aim_point')).toBe(Nfs6AimPointComponent);
    expect(NFS6_TRACK_ADAPTER.handleComponentSelection!('aim_point')).toBeTrue();
    expect(NFS6_TRACK_ADAPTER.handleComponentSelection!('path_point')).toBeFalse();
  });

  it('colours a speed from blue (slowest) through green to red (fastest)', () => {
    expect(nfs6SpeedColor(20, 20, 60)).toBe(0x1a1aff);
    expect(nfs6SpeedColor(60, 20, 60)).toBe(0xff1a1a);
    expect(nfs6SpeedColor(40, 20, 60)).toBe(0x1aff1a);
    // a level of one speed has one colour
    expect(nfs6SpeedColor(44, 44, 44)).toBe(nfs6SpeedColor(10, 44, 44));
  });

  it('shows the chunk centres without a route', async () => {
    const layout = await nfs6LoadLayout(['resources/aipaths.dat/terrain_chunks.json']);
    expect(layout.pointsOnly).toBeTrue();
    expect(layout.splinePoints.length).toBe(1);
    expect(NFS6_TRACK_ADAPTER.route!(layout)).toBeNull();
  });

  it("takes the area to the road point nearest to the selected terrain's vertex or polygon, edits the polygons", async () => {
    const layout = await nfs6LoadLayout(Object.keys(FILES).map(name => `resources/aipaths.dat/${name}`));
    // export axes, z up: in plan by x and y
    const handle = (position: [number, number, number]) =>
      ({ id: '0/5', chunk: 0, position, rotation: null, label: '' }) as SpatialHandle;
    expect(NFS6_TRACK_ADAPTER.handleArea!({}, 'terrain_polygon', '0/5', layout, handle([95, 3, 50]))).toBe(1);
    expect(NFS6_TRACK_ADAPTER.handleArea!({}, 'terrain', '0/5', layout, handle([90, 95, 0]))).toBe(2);
    expect(NFS6_TRACK_ADAPTER.handleArea!({}, 'prop', '3', layout, handle([90, 95, 0]))).toBeNull();
    expect(NFS6_TRACK_ADAPTER.handleArea!({}, 'path_point', '1/0', layout, handle([95, 3, 5]))).toBe(1);
    expect(NFS6_TRACK_ADAPTER.polygonComponent!('terrain_polygon')).toBe(Nfs6PolygonPropertiesComponent);
    expect(NFS6_TRACK_ADAPTER.polygonComponent!('terrain')).toBeNull();
  });
});

describe('NFS Hot Pursuit 2 PC track shading', () => {
  const grass = [0.4, 0.6, 0.2, 1];
  const dirt = [0.6, 0.4, 0.2, 1];
  const shadow = [0.5, 0.5, 0.5, 1];
  const half = [1, 1, 1, 0.5];
  const color = [1, 0.5, 1, 1];

  it("draws each microcode's pixel shader x the vertex colour", () => {
    expect(nfs6TrackPixel('NamedTexture', [grass], color)).toEqual([0.4, 0.3, 0.2, 1]);
    expect(nfs6TrackPixel('NamedGouraud', [], [0.2, 0.4, 0.6, 1])).toEqual([0.2, 0.4, 0.6, 1]);
    // the shadow map multiplies, opaque
    expect(nfs6TrackPixel('ShadowTexture', [shadow, grass], color)).toEqual([0.2, 0.15, 0.1, 1]);
    // the second texture blended into the first by the third's alpha
    const overlay = nfs6TrackPixel('BlendedOverlay', [grass, dirt, half], [1, 1, 1, 1])!;
    expect(overlay.map(x => +x.toFixed(4))).toEqual([0.5, 0.5, 0.2, 1]);
    expect(nfs6TrackPixel('BlendedOverlay', [grass, dirt, [1, 1, 1, 1]], [1, 1, 1, 1])).toEqual(grass);
    // the same of the second and third by the fourth's alpha, x the first (a shadow map)
    const shadowed = nfs6TrackPixel('BlendedWithShadow', [shadow, grass, dirt, [1, 1, 1, 0]], [1, 1, 1, 1])!;
    expect(shadowed.map(x => +x.toFixed(4))).toEqual([0.3, 0.2, 0.1, 1]);
  });

  it('keeps the alpha of the blended microcodes above the alpha test of the track states', () => {
    expect(nfs6TrackPixel('NamedTexture', [[1, 1, 1, 16 / 255]], [1, 1, 1, 1])).toBeNull();
    expect(nfs6TrackPixel('NamedTexture', [[1, 1, 1, 17 / 255]], [1, 1, 1, 1])![3]).toBeCloseTo(17 / 255);
    expect(nfs6TrackPixel('NamedTexture', [half], [1, 1, 1, 0.5])![3]).toBeCloseTo(0.25);
    // the multi-texture microcodes draw opaque, no alpha test
    expect(
      nfs6TrackPixel(
        'ShadowTexture',
        [
          [1, 1, 1, 0],
          [1, 1, 1, 0],
        ],
        [1, 1, 1, 0],
      )![3],
    ).toBe(1);
  });

  it("fogs by the node's density, the sky by its own", () => {
    const fog = { density: 0.32, sky_density: 0.008, color: [104, 110, 103] as [number, number, number] };
    expect(nfs6FogDensity(fog, false)).toBeCloseTo(0.0032);
    expect(nfs6FogDensity(fog, true)).toBeCloseTo(0.008 * 0.32 * 0.04);
    expect(nfs6FogDensity({ density: 300, sky_density: 0 }, false)).toBe(1);
    expect(nfs6FogDensity({ density: -1, sky_density: 0 }, false)).toBe(0);
    expect(nfs6FogFactor(0.0032, 0)).toBe(1);
    expect(nfs6FogFactor(0.0032, 500)).toBeCloseTo(Math.pow(2, -NFS6_FOG_SCALE * 1.6));
  });

  it('draws the opaque states, then every compartment alpha states, in the draw lists order', () => {
    const orders = [
      nfs6TrackRenderOrder('opaqueLOD', 5, 3),
      nfs6TrackRenderOrder('opaque', 0, 3),
      nfs6TrackRenderOrder('opaque', 2, 7),
      nfs6TrackRenderOrder('alpha2', 1, 0),
      nfs6TrackRenderOrder('alpha2LOD', 9, 0),
    ];
    expect([...orders].sort((a, b) => a - b)).toEqual(orders);
  });
});

describe('NFS Hot Pursuit 2 PC compartment chain', () => {
  const square = (x0: number, x1: number) => [
    [x0, 0, x1, 0],
    [x1, 0, x1, 100],
    [x1, 100, x0, 100],
    [x0, 100, x0, 0],
  ];
  // four nodes over the compartments of chunks 0, 1, 2, 0 side by side; chunk 3 out of the chain
  const floors: Nfs6ChainFloors = {
    chain: [0, 1, 2, null],
    floors: { 0: square(0, 100), 1: square(100, 200), 2: square(200, 300) },
  };

  it("tests the camera against the floors' outlines", () => {
    expect(nfs6FloorHolds(square(0, 100), 50, 50)).toBeTrue();
    expect(nfs6FloorHolds(square(0, 100), 150, 50)).toBeFalse();
  });

  it("follows the view's node as the game does", () => {
    expect(nfs6ChainNode(floors, null, 150, 50)).toBe(1);
    expect(nfs6ChainNode(floors, 1, 250, 50)).toBe(2);
    // on no floor: the node stays, node 0 at first
    expect(nfs6ChainNode(floors, 2, 500, 50)).toBe(2);
    expect(nfs6ChainNode(floors, null, 500, 50)).toBe(0);
  });

  it('loads the compartments the game draws at the node', () => {
    // the node, the next, the previous one and the next but one
    expect(nfs6DrawnChunks(floors, 0)).toEqual([0, 1, 2]);
    expect(nfs6DrawnChunks(floors, 1)).toEqual([1, 2, 0]);
    const nodes = [0, 1, 2, 3].map(k => ({
      path: `terrain_chunk_${k}`,
      position: { x: 0, y: 0, z: 0 },
      loadOptions: {},
    }));
    const graph = nfs6ChainGraph(nodes, floors);
    const drawn = (x: number) =>
      [...graph.getNearestDummy(graph.nodes(), { x, y: 50, z: 0 }).walkRead(2)].map(g => g.data.path).sort();
    expect(drawn(250)).toEqual(['terrain_chunk_0', 'terrain_chunk_1', 'terrain_chunk_2']);
    expect(graph.chunk).toBe(2);
    const every = nfs6ChainGraph(nodes, floors, true);
    expect([...every.getNearestDummy(every.nodes(), { x: 250, y: 50, z: 0 }).walkRead(2)].length).toBe(4);
    expect(every.chunk).toBe(2);
  });
});
