import { ChangeDetectorRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MapGraph } from '@gg-web-engine/core';
import { Subject } from 'rxjs';
import { ChangesService } from '../../../../services/changes.service';
import { MainService } from '../../../../services/main.service';
import {
  NFS5_TRACK_ADAPTER,
  nfs5AreaShapes,
  nfs5ChunkProps,
  nfs5HandleArea,
  nfs5HandlePanels,
  nfs5LoadLayout,
  nfs5Overlays,
  nfs5Props,
  nfs5RoutePoint,
  nfs5TagText,
  nfs5TransformPoint,
} from './nfs5-track';
import { TrackLayout, TrackSplinePoint } from './track-map-adapters';
import { Nfs5TrackAreaComponent } from './nfs5-track-area/nfs5-track-area.component';
import { Nfs5TrackSoundComponent } from './nfs5-track-sound/nfs5-track-sound.component';
import { Nfs5TrackSceneElementComponent } from './nfs5-track-scene-element/nfs5-track-scene-element.component';
import { Nfs5PolygonPropertiesComponent } from './nfs5-polygon-properties/nfs5-polygon-properties.component';
import { Nfs5TrackMapEntity, nfs5SoundReach } from '../../../../../nfs-three-lib/nfs5-track-map-entity';
import {
  Nfs5FogKey,
  nfs5FogAt,
  nfs5FogFactor,
  nfs5MeshMaterial,
  nfs5NearestSlice,
  nfs5SkyDistance,
  nfs5TrackMaterial,
  Nfs5TrackMaterialShading,
  nfs5TrackPixel,
  nfs5UvShift,
} from '../../../../../nfs-three-lib/nfs5-track-shading';
import {
  AdditiveBlending,
  BackSide,
  CustomBlending,
  DoubleSide,
  DstColorFactor,
  FrontSide,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  PerspectiveCamera,
  Texture,
  Vector2,
  Vector3,
  ZeroFactor,
} from 'three';

const tag = (text: string) => ({
  $bytes: [...text]
    .map(c => c.charCodeAt(0))
    .concat([0, 0, 0, 0])
    .slice(0, 4),
});

function article(name: string, base: any, extra: any[] = []) {
  return {
    parts: [
      { data: { identifier: 'esaB', data: { flags: 0x610, tag: tag(''), centre: { x: 0, y: 0, z: 0 }, ...base } } },
      { data: { identifier: 'emaN', data: name } },
      ...extra.map(data => ({ data })),
    ],
  };
}

const rt = (x: number, y: number, z: number, info = { lod: 0, animation_index: 0, damage: 0 }) => ({
  identifier: 'rt',
  part_info: info,
  data: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1],
});

// A straight road of 20 slices along +z, 6 m apart: section 0 the slices 0..11, section 1 12..19; one lane each side,
// 6 m wide, the road 8 m either side. Articles: a road piece, a sign at (5, 0, 30), a template sawhorse and a placed one
function crp() {
  const slices = Array.from({ length: 20 }, (_, i) => ({
    position: { x: 0, y: 1, z: i * 6 },
    forward: { x: 0, y: 0, z: 1 },
    right: { x: -1, y: 0, z: 0 },
    up: { x: 0, y: 1, z: 0 },
    lane_bits: 0x18000,
    left_lanes: 1,
    right_lanes: 1,
    left_half_width: 8,
    right_half_width: 8,
    left_lane_width: 6,
    right_lane_width: 6,
  }));
  return {
    resource_id: 'karT',
    common_parts: [
      { data: { identifier: 'cseD', data: 'x' } },
      { data: { identifier: 'DmiS', data: slices } },
      { data: { identifier: 'TmiS', data: [12, 8] } },
    ],
    articles: [
      article('RD0000C (1 ROAD)', {}),
      article('SIGN01', { tag: tag('SIGN'), centre: { x: 5, y: 0, z: 30 } }, [
        { identifier: 'fe', data: { unk0: 3, position: { x: 0, y: 0, z: 0 } } },
      ]),
      article('SAWHORSE', { flags: 0x8610, tag: tag('SAWH') }, [rt(1, 2, 3)]),
      article('SAWHORSE01', { tag: tag('SAWH') }, [
        rt(-4, 0, 60),
        { identifier: 'fe', data: { unk0: 2, position: { x: 0, y: 1, z: 0 } } },
        { identifier: 'fe', data: { unk0: 2, position: { x: 1, y: 1, z: 0 } } },
      ]),
    ],
  };
}

// the route: the slices in order, 10 per chunk
const route: TrackSplinePoint[] = Array.from({ length: 20 }, (_, i) => ({
  position: { x: 0, y: 1, z: i * 6 },
  orientation: 0,
  slice: i,
  chunk: Math.floor(i / 10),
}));

const layout: TrackLayout = {
  chunkPositions: [
    { x: 0, y: 0, z: 27 },
    { x: 0, y: 0, z: 87 },
  ],
  splinePoints: route,
  isClosed: false,
  extra: {
    sections: [
      [0, 11],
      [12, 19],
    ],
    articleChunks: [0, 0, null, 1],
  },
};

describe('NFS5 track', () => {
  it('reads a tag and places a point by an rt', () => {
    expect(nfs5TagText(tag('GAS'))).toBe('GAS');
    expect(nfs5TransformPoint(rt(1, 2, 3).data, { x: 1, y: 1, z: 1 })).toEqual({ x: 2, y: 3, z: 4 });
    expect(nfs5TransformPoint(null, { x: 1, y: 1, z: 1 })).toEqual({ x: 1, y: 1, z: 1 });
  });

  it('takes the tagged articles but the templates as the props', () => {
    expect(nfs5Props(crp())).toEqual([1, 3]);
  });

  it('lists the props of the chunk of a road point', () => {
    expect(nfs5ChunkProps(crp(), 3, layout)).toEqual([{ id: '1', label: '#1 SIGN01 (SIGN)' }]);
    expect(nfs5ChunkProps(crp(), 15, layout).map(x => x.id)).toEqual(['3']);
    expect(NFS5_TRACK_ADAPTER.areaHandles!.title(15, layout)).toBe('Props of chunk 1');
  });

  it('finds the road point of a slice, else the one nearest to a handle', () => {
    expect(nfs5RoutePoint(route, 7, null)).toBe(7);
    expect(nfs5RoutePoint(route, 99, { x: 2, y: 0, z: 61 })).toBe(10);
    expect(nfs5HandleArea('road_point', '4', route, null)).toBe(4);
    expect(nfs5HandleArea('ai_line_reverse', '5', route, null)).toBe(5);
    expect(nfs5HandleArea('prop', '1', route, { x: 5, y: 0, z: 30 })).toBe(5);
    expect(nfs5HandleArea('prop', '1', route, null)).toBeNull();
    // the handle's position is in export axes: x, z, y
    expect(NFS5_TRACK_ADAPTER.handleArea!(crp(), 'light', '3/0', layout, { position: [0, 42, 1] } as any)).toBe(7);
    // a terrain polygon's: the one nearest to its centre
    expect(
      NFS5_TRACK_ADAPTER.handleArea!(crp(), 'terrain_polygon', '12', layout, { position: [3, 89, 0] } as any),
    ).toBe(15);
  });

  it('edits the selected terrain polygons in their own panel', () => {
    expect(NFS5_TRACK_ADAPTER.polygonComponent!('terrain_polygon')).toBe(Nfs5PolygonPropertiesComponent);
    expect(NFS5_TRACK_ADAPTER.polygonComponent!('terrain_vertex')).toBeNull();
  });

  it('draws the road of the area chunk between its edges, its slice and its lanes', () => {
    const shapes = nfs5AreaShapes(crp(), 3, route)!;
    // the chunk's 10 slices: the right edge along, the left one back, closed
    expect(shapes.outline.length).toBe(21);
    // right = -x: the right edge at x -8
    expect(shapes.outline[0]).toEqual({ x: -8, y: 1, z: 0 });
    expect(shapes.slice).toEqual([
      { x: 8, y: 1, z: 18 },
      { x: 0, y: 1, z: 18 },
      { x: -8, y: 1, z: 18 },
    ]);
    expect(shapes.posts.map(p => [p.position.x, p.kind])).toEqual([
      [6, 'verge'],
      [-6, 'verge'],
      [8, 'barrier'],
      [-8, 'barrier'],
    ]);
    expect(nfs5AreaShapes(crp(), 3, [{ position: { x: 0, y: 0, z: 0 }, orientation: 0 }])).toBeNull();
  });

  it("shows an object's Base and a light's effect part", () => {
    expect(nfs5HandlePanels(crp(), 'prop', '1')).toEqual([
      {
        title: 'Object #1 SIGN01 (SIGN)',
        path: 'articles/1/parts/0/data/data',
        fields: ['flags', 'centre', 'box_min', 'box_max'],
      },
    ]);
    expect(nfs5HandlePanels(crp(), 'light', '3/1')[0].path).toBe('articles/3/parts/4/data/data');
    expect(nfs5HandlePanels(crp(), 'road_point', '3')).toEqual([]);
    expect(NFS5_TRACK_ADAPTER.handleComponent!('sound')).toBe(Nfs5TrackSoundComponent);
    expect(NFS5_TRACK_ADAPTER.handleComponent!('trigger')).toBe(Nfs5TrackSceneElementComponent);
    expect(NFS5_TRACK_ADAPTER.handleComponent!('camera')).toBe(Nfs5TrackSceneElementComponent);
    expect(NFS5_TRACK_ADAPTER.handleComponent!('light')).toBeNull();
  });

  it('draws the lanes and the road edges along the sections, the racing lines of the serializer', async () => {
    const lines = {
      lines: [
        {
          points: [
            { x: 1, y: 1, z: 0 },
            { x: 1, y: 1, z: 6 },
          ],
          closed: false,
        },
      ],
    };
    const walls = {
      lines: [
        {
          points: [
            { x: 0, y: 0, z: 0 },
            { x: 0, y: 1, z: 2 },
          ],
          closed: false,
        },
      ],
    };
    spyOn(window, 'fetch').and.callFake(async (path: any) => {
      const name = String(path);
      return new Response(
        JSON.stringify(
          name.endsWith('/ai_line.json') ? lines : name.endsWith('/wall_edges.json') ? walls : { lines: [] },
        ),
      );
    });
    const overlays = await nfs5Overlays(crp(), ['out/ai_line.json', 'out/ai_line_reverse.json', 'out/wall_edges.json']);
    expect(overlays.map(o => o.key)).toEqual(['wall_edges', 'ai_line', 'ai_line_reverse', 'lanes', 'edges']);
    // the walls of the .edg file, switched off at first
    expect(overlays[0].lines).toEqual(walls.lines);
    expect(overlays[0].hidden).toBeTrue();
    expect(overlays[1].lines).toEqual(lines.lines);
    expect(overlays[2].lines).toEqual([]);
    // a lane each side per section, the centres 3 m from the spline
    const lanes = overlays[3].lines;
    expect(lanes.length).toBe(4);
    expect(lanes[0].points.length).toBe(12);
    expect(lanes[0].points[0].x).toBe(-3);
    expect(overlays[4].lines.map(l => l.points[0].x)).toEqual([8, 8, -8, -8]);
  });

  it('reads the layout of the chunked export', async () => {
    const written = {
      closed: true,
      chunks: [{ position: { x: 1, y: 2, z: 3 }, orientation: 0.5 }],
      route: [{ position: { x: 0, y: 0, z: 0 }, orientation: 0, slice: 4, chunk: 0 }],
      roads: [{ closed: false, points: [] }],
      sections: [[0, 9]],
      article_chunks: [0, null],
    };
    spyOn(window, 'fetch').and.callFake(async () => new Response(JSON.stringify(written)));
    const loaded = await nfs5LoadLayout(['out/track_layout.json']);
    expect(loaded.chunkPositions).toEqual([{ x: 1, y: 2, z: 3 }]);
    expect(loaded.splinePoints[0].slice).toBe(4);
    expect(loaded.isClosed).toBeTrue();
    expect(loaded.extra).toEqual({ sections: [[0, 9]], articleChunks: [0, null] });
  });

  it('measures the reach of a sound source as Porsche.exe', () => {
    expect(nfs5SoundReach({ x: 10, y: 4, z: 0 }, { x: 0, y: 0, z: 50 })).toBe(11);
  });

  it("gives a game's controller the lights and sound sources of the loaded chunks", () => {
    const node = { path: 'terrain_chunk_0', position: { x: 10, y: 20, z: 0 }, loadOptions: {} } as any;
    const entity = new Nfs5TrackMapEntity(new MapGraph(node), {
      source: {} as any,
      texturesPath: null,
    });
    (entity as any).dummies.set(node, [
      { name: 'light_3_0', position: { x: 1, y: 2, z: 3 }, type: 'light', flare: 'stry', article: 3, light_ref: '3/0' },
      {
        name: 'sound_0',
        position: { x: 0, y: 0, z: 0 },
        type: 'sound',
        sound: 814,
        mode: 1,
        distance: 50,
        sound_ref: '0',
      },
    ]);
    expect(entity.lights()).toEqual([{ position: { x: 11, y: 22, z: 3 }, flare: 'stry', article: 3, ref: '3/0' }]);
    const [sound] = entity.sounds();
    expect([sound.sound, sound.mode, sound.distance, sound.ref]).toEqual([814, 1, 50, '0']);
    expect(entity.soundsInReach({ x: 10, y: 160, z: 0 }).length).toBe(1);
    expect(entity.soundsInReach({ x: 10, y: 171, z: 0 }).length).toBe(0);
  });
});

describe('NFS5 track shading', () => {
  const shading = (values: Partial<Nfs5TrackMaterialShading> = {}): Nfs5TrackMaterialShading => ({
    method: 'Opaque',
    blend: false,
    blend_mode: 0,
    cull: 1,
    z_bias: 0,
    vertex_colors: true,
    uv_animation: null,
    two_pass: false,
    ...values,
  });
  const key = (slice: number, density: number, color: [number, number, number], sky = 0): Nfs5FogKey => ({
    slice,
    sky_density: sky,
    density,
    sky_color: [0, 0, 0],
    color,
  });

  it("reads a chunk mesh's material from its name", () => {
    expect(nfs5MeshMaterial('terrain_chunk_3_5_lod0_m12_rda2')).toBe(12);
    expect(nfs5MeshMaterial('terrain_chunk_3_5_m7_untextured')).toBe(7);
    expect(nfs5MeshMaterial('terrain_chunk_3_5_lod0_rda2')).toBeNull();
  });

  it('draws texel x vertex colour, cut by the alpha test, opaque without blending', () => {
    expect(nfs5TrackPixel(shading(), [1, 0.5, 0.5, 1], [0.5, 0.5, 1, 1])).toEqual([0.5, 0.25, 0.5, 1]);
    // texels of alpha 10 / 255 and below are not drawn; an opaque material writes alpha 1
    expect(nfs5TrackPixel(shading(), [1, 1, 1, 10 / 255], [1, 1, 1, 1])).toBeNull();
    expect(nfs5TrackPixel(shading(), [1, 1, 1, 0.5], [1, 1, 1, 1])![3]).toBe(1);
    expect(nfs5TrackPixel(shading({ blend: true }), [1, 1, 1, 0.5], [1, 1, 1, 1])![3]).toBe(0.5);
    // without the `df` layer (FullAmbient) the vertices are white; the fog keeps a share of the pixel
    expect(nfs5TrackPixel(shading({ vertex_colors: false }), [0.4, 0.4, 0.4, 1], [0, 0, 0, 1])).toEqual([
      0.4, 0.4, 0.4, 1,
    ]);
    const fogged = nfs5TrackPixel(shading(), [1, 1, 1, 1], [1, 1, 1, 1], 0.25, [0, 0, 0])!;
    expect(fogged.slice(0, 3)).toEqual([0.25, 0.25, 0.25]);
    expect(nfs5FogFactor(0.001, 1000)).toBeCloseTo(Math.exp(-1), 6);
  });

  it('interpolates the fog keys around the slice, cubes the density, wraps around the spline', () => {
    const keys = [key(0, 0.1, [100, 0, 0]), key(100, 0.2, [200, 0, 0]), key(300, 0, [50, 0, 0])];
    const half = nfs5FogAt(keys, 50, 400, false)!;
    expect(half.density).toBeCloseTo(0.15 ** 3, 9);
    expect(half.color).toEqual([150, 0, 0]);
    // past the last key: towards the first, around the circuit (300 -> 400 = 0)
    const around = nfs5FogAt([key(0, 0.1, [100, 0, 0]), key(300, 0.2, [200, 0, 0])], 350, 400, false)!;
    expect(around.density).toBeCloseTo(0.15 ** 3, 9);
    // a later key of no density keeps the earlier key's colour, a fog of no density is not drawn
    expect(nfs5FogAt(keys, 250, 400, false)!.color).toEqual([200, 0, 0]);
    expect(nfs5FogAt(keys, 50, 400, true)).toBeNull();
    expect(nfs5FogAt([keys[0]], 50, 400, false)).toBeNull();
  });

  it('finds the road slice nearest to the camera in the ground plane', () => {
    const slices: [number, number, number][] = [
      [0, 50, 0],
      [10, 0, 10],
      [20, 0, 20],
    ];
    expect(nfs5NearestSlice(slices, 11, 12)).toBe(1);
    expect(nfs5NearestSlice([], 0, 0)).toBe(-1);
  });

  it('scrolls the textures of the UV layer by the 128 Hz ticks', () => {
    expect(nfs5UvShift(null, 3)).toEqual([0, 0, 0]);
    // mode 0: v + frac(ticks x speed x 0.0001), three's v is the game's 1 - v
    const [, dv] = nfs5UvShift([0, 10], 1);
    expect(dv).toBeCloseTo(-0.128, 9);
    expect(nfs5UvShift([0, 10], 10)[1]).toBeCloseTo(-0.28, 9);
    // mode 2: u + (1 - v) x 0.06 sin(ticks x speed x 0.0002 turns)
    expect(nfs5UvShift([2, 10], 1)[2]).toBeCloseTo(0.06 * Math.sin(2 * Math.PI * 128 * 10 * 0.0002), 9);
  });

  it("measures the sky's fog on the horizon band, then on the dome", () => {
    const sky = {
      image: 'sky/spherical.png',
      dome_height: 100,
      dome_curvature: 0.0002,
      dome_scale: 1,
      horizon_top: 200,
    };
    expect(nfs5SkyDistance(sky, 0, 1)).toBe(400);
    // straight up: the dome's height
    expect(nfs5SkyDistance(sky, 1, 0)).toBeCloseTo(100, 9);
    expect(nfs5SkyDistance({ ...sky, dome_scale: 1.5 }, 1, 0)).toBeCloseTo(150, 9);
  });

  it("gives a material its render state's culling, blending and depth bias", () => {
    const uniforms = { nfs5Fog: { value: new Vector2() }, nfs5FogColor: { value: new Vector3() } };
    const opaque = nfs5TrackMaterial(shading(), new Texture(), true, uniforms);
    expect([opaque.side, opaque.transparent, opaque.vertexColors, opaque.polygonOffset]).toEqual([
      FrontSide,
      false,
      true,
      false,
    ]);
    const decal = nfs5TrackMaterial(shading({ blend: true, cull: 0, z_bias: -3 }), null, false, uniforms);
    expect([decal.side, decal.transparent, decal.vertexColors]).toEqual([DoubleSide, true, false]);
    expect([decal.polygonOffset, decal.polygonOffsetUnits]).toEqual([true, -1536]);
    expect(nfs5TrackMaterial(shading({ cull: 2 }), null, true, uniforms).side).toBe(BackSide);
    // the blend of an alpha-blended material: additive, multiplying
    expect(nfs5TrackMaterial(shading({ blend: true, blend_mode: 1 }), null, true, uniforms).blending).toBe(
      AdditiveBlending,
    );
    const multiply = nfs5TrackMaterial(shading({ blend: true, blend_mode: 3 }), null, true, uniforms);
    expect([multiply.blending, multiply.blendSrc, multiply.blendDst]).toEqual([
      CustomBlending,
      DstColorFactor,
      ZeroFactor,
    ]);
    expect(nfs5TrackMaterial(shading({ blend_mode: 1 }), null, true, uniforms).blending).toBe(NormalBlending);
  });

  it('draws the chunks by the materials of track_shading.json, the fog of the slice nearest to the camera', async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const mesh = new Mesh();
    mesh.name = 'terrain_chunk_0_0_m4_rda2';
    const other = new Mesh();
    other.name = 'terrain_chunk_0_1_rda2';
    const object = new Mesh();
    object.add(mesh, other);
    const entity = new Nfs5TrackMapEntity(new MapGraph(node), {
      source: { loadChunk: async () => ({ object, dummies: [], version: '' }) } as any,
      texturesPath: null,
    });
    (entity as any).shading = Promise.resolve({
      format_version: 1,
      materials: { 4: shading({ blend: true }) },
      slices: [
        [0, 0, 0],
        [100, 0, 0],
      ],
      fog: [key(0, 0.1, [255, 0, 0]), key(1, 0.1, [255, 0, 0])],
      sky: null,
    });
    (entity as any).shadingFile = await (entity as any).shading;
    const built = await (entity as any).buildChunk(node);
    expect(built.terrain).toBe(object);
    expect((mesh.material as MeshBasicMaterial).transparent).toBeTrue();
    // a mesh without a material in its name: the terrain material
    expect(other.material).toBe(entity.getTerrainMaterial('rda2'));
    const camera = new PerspectiveCamera();
    camera.position.set(90, 0, 5);
    entity.updateView(camera, 600);
    const fog = (entity as any).uniforms.nfs5Fog.value as Vector2;
    expect(fog.x).toBeCloseTo(0.001, 9);
    expect(fog.y).toBe(1);
    entity.setSceneOption('fog', 'off');
    expect(fog.y).toBe(0);
    expect(entity.sceneOptions().map(o => o.key)).toEqual(['sky', 'fog', 'flares']);
    entity.dispose();
  });
});

describe('Nfs5TrackAreaComponent', () => {
  let component: Nfs5TrackAreaComponent;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        { provide: MainService, useValue: {} },
        { provide: ChangesService, useValue: { change$: new Subject<string>() } },
        { provide: ChangeDetectorRef, useValue: { markForCheck: () => {} } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new Nfs5TrackAreaComponent());
  });

  it("shows the slice of the area's road point and toggles its AI lanes", () => {
    const data = crp();
    component.data = data;
    component.layout = layout;
    component.splineIndex = 5;
    expect(component.sliceIndex).toBe(5);
    expect(component.slice).toBe(data.common_parts[1].data.data[5] as any);
    expect(component.slicePath).toBe('common_parts/1/data/data/5');
    expect(component.section).toEqual({ index: 0, first: 0, last: 11 });
    expect(component.areaInfo).toBe('Road point 5 of the race route, section 0 (slices 0..11), chunk 0');
    // lanes 6 and 7 next to the spline: bits 16 and 15
    expect(component.isLaneOpen(6)).toBeTrue();
    expect(component.isLaneOpen(7)).toBeTrue();
    expect(component.isLaneOpen(8)).toBeFalse();
  });

  it("gives the racing line's offset across the slice", () => {
    component.data = crp();
    component.layout = layout;
    component.splineIndex = 2;
    component.racingLines = [{ id: 'l0', name: 'x0.lsp', data: { points: [{}, {}, { x: -2.5, z: 12 }] } }, null];
    expect(component.linePoint(0)).toEqual({ x: -2.5, z: 12 });
    // right = -x
    expect(component.lineOffset(0)).toBe(2.5);
    expect(component.linePoint(1)).toBeNull();
  });
});
