import { Matrix4, Vector3 } from 'three';
import { MapGraphNodeType } from '@gg-web-engine/core';
import {
  minPixelSizeSlot,
  NFS6_PS2_WORLD_RULES,
  nfs6Ps2FacadeMatrix,
  nfs6Ps2ObjectShown,
} from '../../../../../nfs-three-lib/blackbox-world-map-entity';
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

const chunk = (number: number, x: number) => ({
  name: `Section ${number}`,
  number,
  section: number,
  holder: null,
  position: [x, 0, 5],
  drivable: false,
  objects: 1,
  visible: [],
  boundary: null,
});

const FILES: { [name: string]: any } = {
  // chunks of the sections 11, 99 and 111; the zone 11 lists 11 and 111
  'world_layout.json': {
    format_version: 1,
    game: 'nfs6_ps2',
    chunks: [chunk(11, 50), chunk(99, 60), chunk(111, 70)],
    always: [1],
    outside: [0, 1],
    zones: [
      {
        number: 11,
        boundary: [
          [0, 0],
          [100, 0],
          [100, 100],
          [0, 100],
        ],
        visible: [0, 2],
      },
    ],
  },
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
    expect(layout.chunkPositions).toEqual([
      { x: 50, y: 5, z: 0 },
      { x: 60, y: 5, z: 0 },
      { x: 70, y: 5, z: 0 },
    ]);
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

  it('loads the chunks of the visible zone of the camera, those below 100 outside every zone, all with the switch', async () => {
    const files = Object.keys(FILES).map(name => `resources/TRACKB11.LZC__data/${name}`);
    const layout = await nfs6Ps2LoadLayout(files);
    const nodes: MapGraphNodeType[] = [0, 1, 2].map(i => ({
      path: `terrain_chunk_${i}`,
      position: { x: 0, y: 0, z: 0 },
      loadOptions: {},
    }));
    const loaded = (all: boolean, x: number, y: number) => {
      const graph = NFS6_PS2_TRACK_ADAPTER.chunkGraph!(nodes, layout, all);
      const place = graph.getNearestDummy(graph.nodes(), { x, y, z: 0 });
      return [...place.walkRead(1)].map(g => g.data.path).sort();
    };
    // in the zone: its list and the sections 90..99
    expect(loaded(false, 50, 50)).toEqual(['terrain_chunk_0', 'terrain_chunk_1', 'terrain_chunk_2']);
    expect(loaded(false, 500, 50)).toEqual(['terrain_chunk_0', 'terrain_chunk_1']);
    expect(loaded(true, 500, 50)).toEqual(['terrain_chunk_0', 'terrain_chunk_1', 'terrain_chunk_2']);
    // the graph's nodes are the chunks only
    expect(NFS6_PS2_TRACK_ADAPTER.chunkGraph!(nodes, layout, false).nodes().length).toBe(3);
    expect(NFS6_PS2_TRACK_ADAPTER.allChunksSwitch).toBeTruthy();
  });

  it('draws the objects of the race direction at the slot their size reaches, facades turned to the camera', () => {
    // 0x10 never, 0x4 forward races only, 0x8 backward ones only
    expect([0, 0x4, 0x8, 0x10, 0x201].map(f => nfs6Ps2ObjectShown(f, 'forward'))).toEqual([
      true,
      true,
      false,
      false,
      true,
    ]);
    expect([0x4, 0x8].map(f => nfs6Ps2ObjectShown(f, 'backward'))).toEqual([false, true]);
    // R = 6 + 4 = 10, K = 1000: 10000 / (d - 10); slot 0 from 40 pixels (d <= 260), slot 1 from 16 (d <= 635)
    const meshes = ['a', 'b', null];
    const pixels = [40, 16, 0];
    const at = (d: number) =>
      minPixelSizeSlot(6, new Vector3(d, 0, 0), new Vector3(), new Vector3(1, 0, 0), 1000, meshes, pixels);
    expect([at(100), at(260), at(300), at(635), at(700)]).toEqual([0, 0, 1, 1, null]);
    // behind the camera by more than R
    expect(
      minPixelSizeSlot(6, new Vector3(-20, 0, 0), new Vector3(), new Vector3(1, 0, 0), 1000, meshes, pixels),
    ).toBeNull();
    const o = { flags: 0x8, radius: 6, center: new Vector3(100, 0, 0), meshes, pixels, slot0: null };
    expect(NFS6_PS2_WORLD_RULES.slot(o, new Vector3(), new Vector3(1, 0, 0), 1000, 'forward')).toBeNull();
    expect(NFS6_PS2_WORLD_RULES.slot(o, new Vector3(), new Vector3(1, 0, 0), 1000, 'backward')).toBe(0);
    // the camera south of the facade: its x axis points north, away from the camera
    const m = nfs6Ps2FacadeMatrix(new Vector3(10, 20, 3), new Vector3(10, 0, 3));
    expect(
      new Vector3(1, 0, 0)
        .applyMatrix4(m)
        .toArray()
        .map(v => +v.toFixed(5)),
    ).toEqual([10, 21, 3]);
    expect(m).toBeInstanceOf(Matrix4);
  });

  it('speaks of tracks, an NFSU race of races', () => {
    expect(NFS6_PS2_ROUTE_TEXTS.noun).toBe('track');
    expect(NFS6_PS2_ROUTE_TEXTS.saveHint).toContain('{kind}');
    expect(blackBoxRouteInfo(null)).toBeNull();
    expect(NFSU_ROUTE_TEXTS.noun).toBe('race');
  });
});
