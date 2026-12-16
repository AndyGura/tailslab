import {
  NFS4_TRACK_ADAPTER,
  nfs4AreaShapes,
  nfs4BlockProps,
  nfs4HandleArea,
  nfs4HandlePanels,
  nfs4IsClosed,
  nfs4Overlays,
  nfs4Roads,
  nfs4SplinePoints,
} from './nfs4-track';
import { formatNfs4Glow, parseNfs4Glows, setNfs4Glow } from './nfs4-linked';
import { nfs4BankSounds, Nfs4TrackSourceComponent } from './nfs4-track-source/nfs4-track-source.component';
import { Nfs4PolygonPropertiesComponent } from './nfs4-polygon-properties/nfs4-polygon-properties.component';
import { MapGraph } from '@gg-web-engine/core';
import {
  AdditiveBlending,
  CustomBlending,
  FrontSide,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  OneFactor,
  OneMinusSrcAlphaFactor,
  PerspectiveCamera,
  Texture,
  Vector2,
  Vector3,
  ZeroFactor,
} from 'three';
import { nfs4BillboardTurn, Nfs4TrackMapEntity } from '../../../../../nfs-three-lib/nfs4-track-map-entity';
import { isTrackLightLit, trackLightGlow } from '../../../../../nfs-three-lib/track-light-glows';
import {
  Nfs4Fog,
  nfs4CloudDistance,
  nfs4FogAt,
  nfs4FogDensity,
  nfs4FogRegion,
  nfs4FogFactor,
  nfs4Material,
  nfs4NearestSlice,
  nfs4ScrollShift,
  nfs4SkyFogDensity,
  nfs4TrackMaterial,
  nfs4TrackPixel,
  Nfs4TrackShadingFile,
} from '../../../../../nfs-three-lib/nfs4-track-shading';

// A straight road of 12 slices along +z, 10 apart. Slices 2..4 open on the right onto 10..8 (a shortcut whose ends
// link each other), slices 6..7 on the left onto 11..10 (one end only)
function frd() {
  const vroad = Array.from({ length: 12 }, (_, i) => ({
    ref_point: { x: 0, y: 1, z: i * 10 },
    forward: { x: 0, y: 0, z: 1 },
    left_link: -1,
    right_link: -1,
  }));
  [
    [2, 10],
    [3, 9],
    [4, 8],
  ].forEach(([a, b]) => {
    vroad[a].right_link = b;
    vroad[b].right_link = a;
  });
  vroad[6].left_link = 11;
  vroad[7].left_link = 10;
  return { vroad, blocks_headers: [{ position: { x: 0, y: 0, z: 35 } }, { position: { x: 0, y: 0, z: 95 } }] };
}

describe('NFS4 track', () => {
  it('takes the vroad slice centres in meters as the road spline', () => {
    const points = nfs4SplinePoints(frd());
    expect(points.length).toBe(12);
    expect(points[3].position.z).toBeCloseTo(39);
    expect(points[3].position.y).toBeCloseTo(1.3);
    expect(points[3].orientation).toBe(0);
  });

  it('draws a road from the middle of each linked run of slices to its link, mirrored runs once', () => {
    const roads = nfs4Roads(frd());
    expect(roads.length).toBe(2);
    expect(roads[0].closed).toBeFalse();
    expect(roads[0].points.map(p => Math.round(p.z))).toEqual([39, 117]);
    expect(roads[1].points.map(p => Math.round(p.z))).toEqual([91, 130]);
  });

  it('is used by the NFS4 track adapter', () => {
    const data = frd();
    expect(NFS4_TRACK_ADAPTER.splinePoints!(data).length).toBe(12);
    expect(NFS4_TRACK_ADAPTER.roads!(data).length).toBe(2);
    expect(NFS4_TRACK_ADAPTER.chunkPositions!(data).length).toBe(2);
  });

  // 2 blocks of 8 slices along +z, 10 apart (open: the ends are far apart), the right vector +x (63 / 64 long), walls 5
  // left and 7 right, a lane 3 wide each side; block 0 has a knockable object and a light, block 1 a vertex
  function track() {
    const vroad = Array.from({ length: 16 }, (_, i) => ({
      ref_point: { x: 0, y: 0, z: i * 10 },
      forward: { x: 0, y: 0, z: 63 / 64 },
      right: { x: 63 / 64, y: 0, z: 0 },
      left_wall: 5,
      right_wall: 7,
      left_lane_width: 3,
      right_lane_width: 3,
      left_lanes: 1,
      right_lanes: 1,
      left_link: -1,
      right_link: -1,
    }));
    const noObjects = { object_headers: [], objects: [] };
    const block = (b: number) => ({
      vertices: [{ x: 2, y: 0, z: b * 80 + 71 }],
      lightsrc: b === 0 ? [{ position: { x: 1, y: 2, z: 33 }, glow: 0, unk: 0xffff }] : [],
      soundsrc: [],
      xobj: [{ pt: { x: 4, y: 0, z: 12 } }],
      extra_objects_0:
        b === 0
          ? { object_headers: [{ type: 4, index: 0, pt: { x: 4, y: 0, z: 12 } }], objects: [{ vertices: [] }] }
          : noObjects,
      extra_objects_1: noObjects,
      extra_objects_2: noObjects,
      extra_objects_3: noObjects,
    });
    return {
      vroad,
      blocks_headers: [0, 1].map(b => ({ position: { x: 0, y: 0, z: b * 80 + 35 }, num_slices: 8 })),
      blocks: [block(0), block(1)],
      global_objects_0: noObjects,
      global_objects_1: {
        object_headers: [{ type: 6, pt: { x: 0, y: 0, z: 150 } }],
        objects: [{ vertices: [], special_data: { location: { x: 0, y: 0, z: 150 } } }],
      },
    };
  }

  it('outlines the block between its walls to the next block, the slice from wall to wall, lanes and walls as posts', () => {
    const shapes = nfs4AreaShapes(track(), 3)!;
    // the right wall of slices 0..8, the left one back, closed; metres
    expect(shapes.outline.length).toBe(19);
    expect(shapes.outline[0].x).toBeCloseTo(7 * 1.3);
    expect(shapes.outline[8].z).toBeCloseTo(80 * 1.3);
    expect(shapes.outline[9].x).toBeCloseTo(-5 * 1.3);
    expect(shapes.slice[0].x).toBeCloseTo(-6.5);
    expect(shapes.posts.map(p => [p.kind, Math.round(p.position.x * 10) / 10])).toEqual([
      ['verge', -3.9],
      ['verge', 3.9],
      ['barrier', -6.5],
      ['barrier', 9.1],
    ]);
    expect(nfs4AreaShapes(track(), 16)).toBeNull();
  });

  it('gives the slice of a handle: its own, the nearest of its block to a vertex, an object, a light', () => {
    const data = track();
    expect(nfs4IsClosed(data)).toBeFalse();
    expect(nfs4HandleArea(data, 'road_point', '5')).toBe(5);
    expect(nfs4HandleArea(data, 'ai_line', '9')).toBe(9);
    expect(nfs4HandleArea(data, 'ai_line_reverse', '10')).toBe(10);
    expect(nfs4HandleArea(data, 'terrain_vertex', '1/0')).toBe(15);
    expect(nfs4HandleArea(data, 'light', '0/0')).toBe(3);
    expect(nfs4HandleArea(data, 'prop', '0/0/0')).toBe(1);
    // a global object: the nearest slice of its nearest block
    expect(nfs4HandleArea(data, 'prop', 'g1/0')).toBe(15);
  });

  it('gives a terrain polygon the slice of its block nearest to its centre, its properties the polygon panel', () => {
    const data: any = track();
    // block 1 (slices 8..15 at z 80..150): a high-res track polygon around z 100, a block object's at z 140
    data.blocks[1].vertices = [
      { x: 0, y: 0, z: 98 },
      { x: 2, y: 0, z: 98 },
      { x: 2, y: 0, z: 102 },
      { x: 0, y: 0, z: 102 },
      { x: 0, y: 0, z: 140 },
    ];
    data.blocks[1].polygons_high_res_track = [{ vertices: [0, 1, 2, 3] }];
    data.blocks[1].polygons_objects_0 = [{ vertices: [4, 4, 4, 4] }];
    expect(nfs4HandleArea(data, 'terrain_polygon', '1/4/0')).toBe(10);
    expect(nfs4HandleArea(data, 'terrain_polygon', '1/7/0')).toBe(14);
    expect(nfs4HandleArea(data, 'terrain_polygon', '1/5/0')).toBeNull();
    expect(NFS4_TRACK_ADAPTER.polygonComponent!('terrain_polygon')).toBe(Nfs4PolygonPropertiesComponent);
    expect(NFS4_TRACK_ADAPTER.polygonComponent!('light')).toBeNull();
  });

  it("lists a block's objects, the global ones nearest to it too, and shows an object with its collision reference", () => {
    const data = track();
    expect(nfs4BlockProps(data, 3)).toEqual([{ id: '0/0/0', label: '#0/0/0 knockable' }]);
    expect(nfs4BlockProps(data, 12)).toEqual([{ id: 'g1/0', label: 'Global #g1/0 physics' }]);
    expect(nfs4HandlePanels(data, 'prop', '0/0/0')[0].fields).not.toContain('type');
    expect(nfs4HandlePanels(data, 'prop', '0/0/0').map(p => p.path)).toEqual([
      'blocks/0/extra_objects_0/object_headers/0',
      'blocks/0/xobj/0',
    ]);
    expect(nfs4HandlePanels(data, 'prop', 'g1/0').map(p => p.path)).toEqual([
      'global_objects_1/object_headers/0',
      'global_objects_1/objects/0/special_data',
    ]);
    expect(nfs4HandlePanels(data, 'road_point', '2')).toEqual([]);
  });

  it('draws the lane centres and the walls of the slices, the AI lines of the files', async () => {
    const [aiLine, reverseLine, lanes, walls] = await nfs4Overlays(track(), []);
    expect(aiLine.lines).toEqual([]);
    expect(reverseLine.key).toBe('ai_line_reverse');
    expect(reverseLine.lines).toEqual([]);
    expect(lanes.lines.map(l => [l.points.length, Math.round(l.points[0].x * 100) / 100])).toEqual([
      [16, 1.95],
      [16, -1.95],
    ]);
    expect(walls.lines.length).toBe(2);
  });

  it("shows a light's and a sound source's position in their data panel, the rest in their section", () => {
    const data = track();
    expect(nfs4HandlePanels(data, 'light', '0/0')).toEqual([
      { title: 'Light source 0 of block 0', path: 'blocks/0/lightsrc/0', fields: ['position', 'unk'] },
    ]);
    expect(NFS4_TRACK_ADAPTER.handleComponent!('light')).toBe(Nfs4TrackSourceComponent);
    expect(NFS4_TRACK_ADAPTER.handleComponent!('sound')).toBe(Nfs4TrackSourceComponent);
    expect(NFS4_TRACK_ADAPTER.handleComponent!('prop')).toBeNull();
  });

  it("reads the glows of [track glows] over the game's and writes a glow back into its line", () => {
    const text = '[light]\r\nAmbientRed=100\r\n[Track Glows]\r\nGLOW1=[200, 1, 2, 3], 1, 5, 27, 4.5, (2, 3), T2\r\n';
    const glows = parseNfs4Glows(text);
    expect(glows.length).toBe(32);
    expect(glows[1]).toEqual({
      alpha: 200,
      red: 1,
      green: 2,
      blue: 3,
      blinks: 1,
      blink_shift: 5,
      blink_phase: 27,
      size: 4.5,
      on_seconds: 2,
      off_seconds: 3,
      start_stage: 2,
    });
    // the game's glow 7: red, blinking every 2 s
    expect([glows[7].red, glows[7].blinks, glows[7].blink_shift, glows[7].size]).toEqual([255, 1, 6, 3.125]);
    // the key's line replaced (its spelling kept), a missing one added to the section, the line breaks kept
    let edited = setNfs4Glow(text, 1, { ...glows[1], size: 6 });
    expect(edited).toContain('GLOW1=[200,1,2,3], 1, 5, 27, 6.00, (2, 3), T2\r\n');
    edited = setNfs4Glow(edited, 4, { ...glows[4], red: 9 });
    expect(edited.split('\r\n').slice(3, 5)).toEqual([
      'GLOW1=[200,1,2,3], 1, 5, 27, 6.00, (2, 3), T2',
      'glow4=' + formatNfs4Glow({ ...glows[4], red: 9 }),
    ]);
    expect(parseNfs4Glows(edited)[4].red).toBe(9);
    expect(parseNfs4Glows(setNfs4Glow('', 0, glows[1]))[0]).toEqual(glows[1]);
    // a size of more decimals kept as it is
    expect(formatNfs4Glow({ ...glows[1], size: 3.125 })).toContain(', 3.125, ');
    expect(formatNfs4Glow({ ...glows[1], size: 3 })).toContain(', 3.00, ');
  });

  it('reads and writes the glows of the first [track glows] only, as the game reads them', () => {
    const text = '[track glows]\nglow3=[1,2,3,4]\n[other]\n[Track Glows]\nglow4=[5,6,7,8]\n';
    const glows = parseNfs4Glows(text);
    expect([glows[3].alpha, glows[3].red]).toEqual([1, 2]);
    // the game's glow 4, not the second section's
    expect(glows[4].alpha).not.toBe(5);
    // a new glow 4 added to the first section, the second one left as it is
    const edited = setNfs4Glow(text, 4, { ...glows[4], red: 9 });
    expect(edited.split('\n').slice(0, 3)).toEqual([
      '[track glows]',
      'glow3=[1,2,3,4]',
      'glow4=' + formatNfs4Glow({ ...glows[4], red: 9 }),
    ]);
    expect(edited).toContain('[Track Glows]\nglow4=[5,6,7,8]\n');
    expect(parseNfs4Glows(edited)[4].red).toBe(9);
  });

  it('lists the sounds of the track sound bank by their slots', () => {
    const tags = (samples: number, loop: boolean) => [
      { tag: 'num_samples', value: samples },
      { tag: 'sampling_rate', value: 11025 },
      ...(loop ? [{ tag: 'loop_end', value: samples - 1 }] : []),
    ];
    const bank = {
      items_descr: [76, 0, 120, 0, 152],
      items: [{ tags: tags(11025, true) }, { tags: tags(22050, false) }, { tags: [] }],
    };
    expect(nfs4BankSounds(bank)).toEqual([
      { index: 0, seconds: 1, loops: true },
      { index: 2, seconds: 2, loops: false },
      { index: 4, seconds: null, loops: false },
    ]);
  });

  it("turns a billboard to face the camera: the model's +y from the camera to it", () => {
    // camera south of it: as stored; west of it: a quarter turn clockwise (+y to +x)
    expect(nfs4BillboardTurn({ x: 0, y: 10, z: 0 }, { x: 0, y: 0, z: 5 })).toBeCloseTo(0);
    const turn = nfs4BillboardTurn({ x: 10, y: 0, z: 0 }, { x: 0, y: 0, z: 0 });
    expect([-Math.sin(turn), Math.cos(turn)].map(v => Math.round(v * 1000) / 1000)).toEqual([1, 0]);
  });

  it('lights a glow by its blinking, on / off times and start light stage', () => {
    const glow = trackLightGlow({
      name: 'light_0_0',
      position: { x: 1, y: 2, z: 3 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      type: 'light',
      color: '#ff8000',
      alpha: 0.5,
      size: 5,
      blink_bit: 6,
      blink_phase: 0,
    } as any)!;
    expect(glow.color).toEqual([1, 128 / 255, 0, 0.5]);
    // off while bit 6 of the tick is 1: 64 ticks lit, 64 off
    expect([0, 63, 64, 127, 128].map(t => isTrackLightLit(glow, t, 0))).toEqual([true, true, false, false, true]);
    const timed = { ...glow, blinkBit: -1, onTicks: 128, offTicks: 64 };
    expect([0, 127, 128, 191, 192].map(t => isTrackLightLit(timed, t, 0))).toEqual([true, true, false, false, true]);
    // T2: lit in the last second before the start only
    const start = { ...glow, blinkBit: -1, startStage: 2 };
    expect([0, 1, 2, 3].map(stage => isTrackLightLit(start, 0, stage))).toEqual([false, true, false, false]);
    expect(trackLightGlow({ name: 'prop_0', type: 'model' } as any)).toBeNull();
  });
});

describe('NFS4 track shading', () => {
  const fog = (): Nfs4Fog => ({
    color: [150, 150, 200],
    density: 30,
    horizon: 0.75,
    regions: [
      {
        start: 100,
        center: 200,
        end: 300,
        start_color: [100, 0, 0],
        center_color: [200, 100, 50],
        end_color: [0, 0, 0],
        start_density: 30,
        center_density: 90,
        end_density: 10,
      },
    ],
  });

  it("reads a material's texture and what the game draws otherwise from its name", () => {
    expect(nfs4Material('ROAD')).toEqual({ texture: 'ROAD', animation: null, scroll: null, wrap: false, lane: false });
    expect(nfs4Material('FLG1@a3x5@w')).toEqual({
      texture: 'FLG1',
      animation: { frames: 3, ticks: 5 },
      scroll: null,
      wrap: true,
      lane: false,
    });
    // scrolling and lane textures
    expect(nfs4Material('WTF2@s15x1024')).toEqual(
      jasmine.objectContaining({ scroll: { k: 15, period: 1024 }, wrap: true }),
    );
    expect(nfs4Material('lin5@l')).toEqual(jasmine.objectContaining({ texture: 'lin5', lane: true, wrap: false }));
  });

  it('scrolls a texture by its period of 64 Hz ticks', () => {
    const scroll = { k: 15, period: 1024 };
    expect(nfs4ScrollShift(scroll, 0)).toBe(0);
    // 512 ticks: half the period
    expect(nfs4ScrollShift(scroll, 8)).toBe(7.5);
    expect(nfs4ScrollShift(scroll, 16)).toBe(0);
    expect(nfs4ScrollShift({ k: 2, period: 256 }, 1)).toBe(0.5);
  });

  it('takes the fog of the region holding the slice, blended towards its centre, else the ini fog', () => {
    expect(nfs4FogAt(fog(), 50)).toEqual({ density: 30, color: [150, 150, 200] });
    expect(nfs4FogAt(fog(), 200)).toEqual({ density: 90, color: [200, 100, 50] });
    // a quarter of the way from the start: trunc(c x 0.75 + s x 0.25)... from the centre: 3 quarters
    expect(nfs4FogAt(fog(), 125)).toEqual({ density: 45, color: [125, 25, 12] });
    expect(nfs4FogAt(fog(), 275)).toEqual({ density: 30, color: [50, 25, 12] });
    // a region without a density is skipped
    const none = fog();
    none.regions[0] = { ...none.regions[0], start_density: 0, center_density: 0, end_density: 0 };
    expect(nfs4FogAt(none, 200)).toEqual({ density: 30, color: [150, 150, 200] });
  });

  it("fogs the track and the sky by the game's densities", () => {
    // 1 / ((100 - d) x 5) per file unit, none for 0
    expect(nfs4FogDensity(30)).toBeCloseTo(1 / 350, 12);
    expect(nfs4FogDensity(100)).toBeCloseTo(1 / 5, 12);
    expect(nfs4FogDensity(0)).toBe(0);
    // the sky: times round((1 - fogHorizon) x hrzfRadius / 100)
    expect(nfs4SkyFogDensity(30, 0.75, 1200)).toBeCloseTo(1 / 1050, 12);
    expect(nfs4SkyFogDensity(30, 1, 1200)).toBe(0);
    expect(nfs4FogFactor(1 / 350, 350)).toBeCloseTo(Math.exp(-1), 12);
  });

  it('draws texel x vertex colour, an additive texture at half, cut by the alpha test, fogged', () => {
    expect(nfs4TrackPixel(null, [1, 0.5, 0.25, 1], [0.5, 0.5, 1])).toEqual([0.5, 0.25, 0.25, 1]);
    expect(nfs4TrackPixel(null, [1, 1, 1, 0], [1, 1, 1])).toBeNull();
    const half = 0x7f / 255;
    expect(nfs4TrackPixel('additive', [1, 1, 1, 1], [0, 0, 0])).toEqual([half, half, half, half]);
    expect(nfs4TrackPixel(null, [1, 1, 1, 1], [1, 1, 1], 0.25, [0, 0, 0])).toEqual([0.25, 0.25, 0.25, 1]);
  });

  it('finds the slice nearest to the camera in the ground plane, the dome over the eye', () => {
    expect(
      nfs4NearestSlice(
        [
          [0, 0, 0],
          [0, 50, 100],
        ],
        0,
        90,
      ),
    ).toBe(1);
    expect(nfs4NearestSlice([], 0, 0)).toBe(-1);
    // straight up: offset + height; a ray below the dome never meets it
    expect(nfs4CloudDistance(100, 100, 1, 0)!).toBeCloseTo(200, 2);
    expect(nfs4CloudDistance(100, 100, -0.1, 0.99)).toBeNull();
  });

  it("blends every material, draws the export's front faces, sorts the translucent, additive and lane ones", () => {
    const uniforms = { nfs4Fog: { value: new Vector2() }, nfs4FogColor: { value: new Vector3() } };
    const opaque = nfs4TrackMaterial(null, nfs4Material('ROAD'), true, true, uniforms);
    expect([opaque.side, opaque.transparent, opaque.depthWrite, opaque.vertexColors]).toEqual([
      FrontSide,
      false,
      true,
      true,
    ]);
    expect([opaque.blending, opaque.blendDst]).toEqual([CustomBlending, OneMinusSrcAlphaFactor]);
    // the canvas kept opaque under an edge of partial alpha
    expect([opaque.blendSrcAlpha, opaque.blendDstAlpha]).toEqual([OneFactor, OneMinusSrcAlphaFactor]);
    const translucent = nfs4TrackMaterial('translucent', nfs4Material('RVR1'), true, true, uniforms);
    expect([translucent.transparent, translucent.depthWrite, translucent.blending]).toEqual([
      true,
      true,
      NormalBlending,
    ]);
    const additive = nfs4TrackMaterial('additive', nfs4Material('LRAY'), true, true, uniforms);
    expect([additive.transparent, additive.depthWrite, additive.vertexColors, additive.blendDst]).toEqual([
      true,
      false,
      false,
      OneFactor,
    ]);
    expect(additive.blending).not.toBe(AdditiveBlending);
    expect([additive.blendSrcAlpha, additive.blendDstAlpha]).toEqual([ZeroFactor, OneFactor]);
    const lane = nfs4TrackMaterial(null, nfs4Material('lin0@l'), true, true, uniforms);
    expect([lane.transparent, lane.depthWrite, lane.polygonOffset]).toEqual([true, false, true]);
  });

  it('draws the chunks by the materials of track_shading.json, the fog of the slice nearest to the camera', async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const road = new Mesh();
    road.name = 'block_0_lod0__ROAD';
    const water = new Mesh();
    water.name = 'block_0_objects__RVR1@s15x1024';
    const object = new Mesh();
    object.add(road, water);
    const source: any = { loadChunk: async () => ({ object, dummies: [], version: '' }) };
    const entity = new Nfs4TrackMapEntity(new MapGraph(node), { source, texturesPath: null });
    const file: Nfs4TrackShadingFile = {
      format_version: 1,
      scale: 1.3,
      textures: { RVR1: 'translucent' },
      animations: {},
      fog: fog(),
      slices: Array.from({ length: 301 }, (_, i) => [0, 0, i] as [number, number, number]),
      sky: null,
    };
    (entity as any).shading = Promise.resolve(file);
    (entity as any).shadingFile = file;
    const built = await (entity as any).buildChunk(node);
    expect(built.terrain).toBe(object);
    expect((road.material as MeshBasicMaterial).transparent).toBeFalse();
    expect((water.material as MeshBasicMaterial).transparent).toBeTrue();
    // the same material for the same name and colours
    expect(entity.getTerrainMaterial('ROAD', false)).toBe(road.material as MeshBasicMaterial);
    const camera = new PerspectiveCamera();
    camera.position.set(0, 200, 5);
    entity.updateView(camera, 600);
    const uniforms = (entity as any).uniforms;
    // the region's centre: density 90, per metre of the file units x 1.3
    expect(uniforms.nfs4Fog.value.x).toBeCloseTo(1 / 50 / 1.3, 9);
    expect(uniforms.nfs4Fog.value.y).toBe(1);
    expect(uniforms.nfs4FogColor.value.toArray()).toEqual([200 / 255, 100 / 255, 50 / 255]);
    entity.setSceneOption('fog', 'off');
    expect(uniforms.nfs4Fog.value.y).toBe(0);
    // the chunks drawn in the file units (nfs-web's NFS4 app: the export's metres / 1.3): per drawn unit
    source.scale = 1 / 1.3;
    entity.setSceneOption('fog', 'on');
    expect(uniforms.nfs4Fog.value.x).toBeCloseTo(1 / 50, 9);
    expect(entity.sceneOptions().map(o => o.key)).toEqual(['sky', 'fog', 'glows']);
    // its regions only (nfs-web's Classic World): where the game changes the fog, none away from its regions
    entity.setSceneOption('fog', 'zones');
    expect(uniforms.nfs4Fog.value.y).toBe(1);
    camera.position.set(0, 20, 5);
    entity.updateView(camera, 600);
    expect(uniforms.nfs4Fog.value.y).toBe(0);
    expect(nfs4FogRegion(fog(), 150)?.center).toBe(200);
    expect(nfs4FogRegion(fog(), 20)).toBeNull();
    entity.dispose();
  });

  it("flips its textures for the OBJ chunks' UVs, not for a GLB source's (`uvOrigin` 'top')", async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    for (const [uvOrigin, flipY] of [
      [undefined, true],
      ['top', false],
    ] as const) {
      const entity = new Nfs4TrackMapEntity(new MapGraph(node), {
        source: { uvOrigin } as any,
        texturesPath: 'textures',
      });
      (entity.textureLoader as any).loadAsync = async () => new Texture();
      expect((await (entity as any).texture('ROAD', true)).flipY).toBe(flipY);
      entity.dispose();
    }
  });

  it("keeps the game's sky hidden when the viewer's was chosen before it was loaded", async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const entity = new Nfs4TrackMapEntity(new MapGraph(node), { source: {} as any, texturesPath: null });
    (entity as any)._world = { addEntity: () => {} };
    (entity.textureLoader as any).loadAsync = async () => new Texture();
    entity.setSceneOption('sky', 'viewer');
    await (entity as any).loadSky({
      images: { sky: 's.png', clouds: 'c.png', band: 'b.png' },
      radius: 1,
      clear_color: [0, 0, 0],
      cloud: null,
    });
    const sky: Mesh = (entity as any).sky;
    // gg-web-engine gives the meshes their entities' visibility again (an entity added, its parent shown)
    entity.updateVisibility();
    expect(sky.visible).toBe(false);
    entity.setSceneOption('sky', 'game');
    expect(sky.visible).toBe(true);
    (entity as any)._world = null;
    entity.dispose();
  });
});
