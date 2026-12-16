import { MapGraph } from '@gg-web-engine/core';
import {
  ClampToEdgeWrapping,
  DoubleSide,
  LinearFilter,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  OrthographicCamera,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  WebGLRenderer,
  WebGLRenderTarget,
} from 'three';
import { Nfs2TrackMapEntity } from '../../../../../nfs-three-lib/nfs2-track-map-entity';
import {
  Nfs2Fog,
  nfs2FogAt,
  nfs2FogFactor,
  nfs2LoadedTexel,
  nfs2Material,
  nfs2NearestSlice,
  nfs2TrackMaterial,
  nfs2TrackPixel,
  Nfs2TrackShadingFile,
} from '../../../../../nfs-three-lib/nfs2-track-shading';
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

  it("gives a terrain polygon's area: the slice of its block nearest to it", () => {
    const layout = { chunkPositions: [], splinePoints: slices(), isClosed: true };
    // block 1's polygon near slice 11 (z 55; export axes [x, z, y]), and one past block 0's last slice
    const polygon = (id: string, z: number) => ({ id, position: [1, z, 0] }) as any;
    expect(nfs2HandleArea(trk(), 'terrain_polygon', '1/4/3', layout, polygon('1/4/3', 56))).toBe(11);
    expect(nfs2HandleArea(trk(), 'terrain_polygon', '0/0/2', layout, polygon('0/0/2', 60))).toBe(7);
    // without the layout: the block's first slice
    expect(nfs2HandleArea(trk(), 'terrain_polygon', '1/4/3', null, polygon('1/4/3', 56))).toBe(8);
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

describe('NFS2 track shading', () => {
  // TR04's start: table 0 of 0.002 / m, a zone of table 14 (0.016 / m) and its own colour over slices 606..752
  const fog = (): Nfs2Fog => ({
    color: [0x84, 0x82, 0x84],
    densities: Array.from({ length: 20 }, (_, i) => 0.002 + i * 0.001),
    zones: [[606, 752, [0x82, 0x84, 0x90], 14]],
    band_depth: 100,
  });

  it("reads a material's texture and animation from its name", () => {
    expect(nfs2Material('ROAD')).toEqual({ texture: 'ROAD', animation: null });
    expect(nfs2Material('0196@a4x7')).toEqual({ texture: '0196', animation: { frames: 4, ticks: 7 } });
  });

  it("takes the fog of the zone holding the camera's slice, else the track's colour and table 0", () => {
    expect(nfs2FogAt(fog(), 10)).toEqual({ density: 0.002, color: [0x84, 0x82, 0x84] });
    expect(nfs2FogAt(fog(), 606).density).toBeCloseTo(0.016, 9);
    expect(nfs2FogAt(fog(), 752).color).toEqual([0x82, 0x84, 0x90]);
    expect(nfs2FogAt(fog(), 753).density).toBe(0.002);
    // Glide's EXP table: 1 - exp(-density x w) fog at the eye depth w in metres
    expect(nfs2FogFactor(0.002, 500)).toBeCloseTo(Math.exp(-1), 9);
    expect(
      nfs2NearestSlice(
        [
          [0, 0, 0],
          [0, 0, 10],
          [0, 0, 20],
        ],
        1,
        12,
      ),
    ).toBe(1);
  });

  it("loads a 32-bit image's texels as nfs2sea.exe: its colour key transparent, a texel 0 opaque black", () => {
    // TR04's lava flames (0202..0207, 0318.., 0329..): the key green opaque in the file
    expect(nfs2LoadedTexel([0, 251, 0, 255])).toEqual([0, 0, 0, 0]);
    expect(nfs2LoadedTexel([0, 248, 0, 255])).toEqual([0, 0, 0, 0]);
    expect(nfs2LoadedTexel([0, 0, 0, 0])).toEqual([0, 0, 0, 255]);
    expect(nfs2LoadedTexel([200, 100, 50, 160])).toEqual([200, 100, 50, 160]);
    // only the opaque key
    expect(nfs2LoadedTexel([0, 251, 0, 224])).toEqual([0, 251, 0, 224]);
  });

  it("draws a 32-bit image's texels as the game loads them: its colour key cut out, filtered after", () => {
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ canvas: document.createElement('canvas') });
    } catch {
      pending('no WebGL');
      return;
    }
    const errors: string[] = [];
    renderer.debug.onShaderError = (gl, program) => errors.push(gl.getProgramInfoLog(program) ?? 'shader error');
    renderer.setClearColor(0xff00ff, 1);
    const target = new WebGLRenderTarget(4, 1);
    const uniforms = {
      nfs2Fog: { value: new Vector2(0, 0) },
      nfs2FogColor: { value: new Vector3() },
      nfs2Gamma: { value: 1 },
    };
    const material = nfs2TrackMaterial('translucent', true, false, uniforms, 16);
    const scene = new Scene();
    scene.add(new Mesh(new PlaneGeometry(2, 2), material));
    const camera = new OrthographicCamera(-1, 1, 1, -1, 0, 2);
    camera.position.z = 1;
    // the first and last texel of a 2 x 1 image drawn on 4 x 1 pixels (RGBA, linear in the target)
    const draw = (texels: number[], image32: boolean) => {
      const texture = new Texture(new ImageData(new Uint8ClampedArray(texels), 2, 1));
      texture.colorSpace = SRGBColorSpace;
      texture.flipY = false;
      texture.minFilter = texture.magFilter = LinearFilter;
      texture.generateMipmaps = false;
      texture.userData['nfs2Image32'] = image32;
      texture.needsUpdate = true;
      (material.userData['nfs2Map'] as { value: Texture }).value = texture;
      renderer.setRenderTarget(target);
      renderer.render(scene, camera);
      const pixels = new Uint8Array(16);
      renderer.readRenderTargetPixels(target, 0, 0, 4, 1, pixels);
      texture.dispose();
      return [Array.from(pixels.slice(0, 4)), Array.from(pixels.slice(12, 16)).map(v => v / 255)];
    };
    const linear = (v: number) => Math.pow((v / 255 + 0.055) / 1.055, 2.4);
    // a 32-bit image: the key green (opaque in the file) cut out, a flame texel drawn
    const [key, flame] = draw([0, 251, 0, 255, 250, 200, 0, 255], true);
    expect(key).toEqual([255, 0, 255, 255]);
    expect(flame[0]).toBeCloseTo(linear(250), 1);
    expect(flame[1]).toBeCloseTo(linear(200), 1);
    expect(flame[2]).toBeCloseTo(0, 1);
    // its texel 0 opaque black; a 16-bit frame of the same animation: its key (0 in the PNG) cut out
    expect(draw([0, 0, 0, 0, 250, 200, 0, 255], true)[0]).toEqual([0, 0, 0, 255]);
    expect(draw([0, 0, 0, 0, 250, 200, 0, 255], false)[0]).toEqual([255, 0, 255, 255]);
    expect(errors).toEqual([]);
    renderer.dispose();
    target.dispose();
    material.dispose();
  });

  it('draws texel x corner shade, cut by the alpha test, fogged, through the gamma', () => {
    const shade = 218 / 255;
    expect(nfs2TrackPixel([1, 1, 1, 1], [shade, shade, shade])).toEqual([shade, shade, shade, 1]);
    // the colour key (alpha 0) and alpha up to 0x10 dropped
    expect(nfs2TrackPixel([1, 1, 1, 16 / 255], [1, 1, 1])).toBeNull();
    expect(nfs2TrackPixel([1, 1, 1, 17 / 255], [1, 1, 1])).not.toBeNull();
    // half fogged towards black, then the gamma 1.5 of the screen
    const p = nfs2TrackPixel([0.5, 0.5, 0.5, 1], [1, 1, 1], 0.5, [0, 0, 0], 1.5)!;
    expect(p[0]).toBeCloseTo(Math.pow(0.25, 1 / 1.5), 9);
  });

  it('draws the chunks by the materials of track_shading.json, both sides, the fog of the nearest slice', async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const road = new Mesh();
    road.name = 'block_0_lod0__ROAD';
    const flame = new Mesh();
    flame.name = 'block_0_lod0__LFL1@a4x3';
    const object = new Mesh();
    object.add(road, flame);
    const source: any = { loadChunk: async () => ({ object, dummies: [], version: '' }) };
    const entity = new Nfs2TrackMapEntity(new MapGraph(node), { source, texturesPath: null });
    const file: Nfs2TrackShadingFile = {
      format_version: 1,
      gamma: 1.5,
      alpha_reference: 16,
      textures: { LFL1: 'translucent', '0192': 'keyed' },
      animations: { 'LFL1@a4x3': { fps: 64 / 3, frames: ['LFL1', 'LFL2', 'LFL3', 'LFL4'] } },
      fog: fog(),
      slices: Array.from({ length: 800 }, (_, i) => [0, 0, i] as [number, number, number]),
      sky: null,
    };
    (entity as any).shading = Promise.resolve(file);
    (entity as any).shadingFile = file;
    (entity as any).uniforms.nfs2Gamma.value = file.gamma;
    const built = await (entity as any).buildChunk(node);
    expect(built.terrain).toBe(object);
    const roadMaterial = road.material as MeshBasicMaterial;
    const flameMaterial = flame.material as MeshBasicMaterial;
    // with the opaque meshes; the ones with texels of partial alpha after them, back to front: a palm's soft edge over
    // what is behind it, not over the sky drawn before it (the terrain behind it then dropped by the depth test)
    expect([roadMaterial.transparent, roadMaterial.blending, roadMaterial.side]).toEqual([
      false,
      NormalBlending,
      DoubleSide,
    ]);
    expect([flameMaterial.transparent, flameMaterial.blending, flameMaterial.depthWrite]).toEqual([
      true,
      NormalBlending,
      true,
    ]);
    expect((entity.getTerrainMaterial('0192', true) as MeshBasicMaterial).transparent).toBeTrue();
    expect(entity.getTerrainMaterial('ROAD', false)).toBe(roadMaterial);
    const camera = new PerspectiveCamera();
    camera.position.set(0, 700, 5);
    entity.updateView(camera, 600);
    const uniforms = (entity as any).uniforms;
    expect(uniforms.nfs2Fog.value.x).toBeCloseTo(0.016, 9);
    expect(uniforms.nfs2Fog.value.y).toBe(1);
    expect(uniforms.nfs2Gamma.value).toBe(1.5);
    expect(uniforms.nfs2FogColor.value.toArray()).toEqual([0x82 / 255, 0x84 / 255, 0x90 / 255]);
    entity.setSceneOption('fog', 'off');
    expect(uniforms.nfs2Fog.value.y).toBe(0);
    // the chunks drawn twice their size: the density per drawn unit
    source.scale = 2;
    entity.setSceneOption('fog', 'on');
    expect(uniforms.nfs2Fog.value.x).toBeCloseTo(0.008, 9);
    expect(entity.sceneOptions().map(o => o.key)).toEqual(['sky', 'fog']);
    // its zones only (nfs-web's Classic World): where the game changes the fog, none away from its zones
    entity.setSceneOption('fog', 'zones');
    expect(uniforms.nfs2Fog.value.y).toBe(1);
    camera.position.set(0, 10, 5);
    entity.updateView(camera, 600);
    expect(uniforms.nfs2Fog.value.y).toBe(0);
    expect(entity.sceneOptions()[1].value).toBe('zones');
    entity.dispose();
  });

  it("flips its textures for the OBJ chunks' UVs, not for a GLB source's (`uvOrigin` 'top')", async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    for (const [uvOrigin, flipY] of [
      [undefined, true],
      ['top', false],
    ] as const) {
      const entity = new Nfs2TrackMapEntity(new MapGraph(node), {
        source: { uvOrigin } as any,
        texturesPath: 'textures',
      });
      (entity.textureLoader as any).loadAsync = async () => new Texture();
      expect((await (entity as any).texture('ROAD')).flipY).toBe(flipY);
      entity.dispose();
    }
  });

  it('clamps its textures as Glide does, filtered bilinearly', async () => {
    // a wrapped edge takes in the opposite one: TR04's half palms (0192 / 0193) drew their trunk column at the outer
    // edge, a line the whole height of the prop
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const entity = new Nfs2TrackMapEntity(new MapGraph(node), { source: {} as any, texturesPath: 'textures' });
    (entity.textureLoader as any).loadAsync = async () => new Texture();
    (entity as any).shadingFile = { textures: { '0318': 'translucent' }, animations: {} };
    const texture: Texture = await (entity as any).texture('0192');
    expect([texture.wrapS, texture.wrapT]).toEqual([ClampToEdgeWrapping, ClampToEdgeWrapping]);
    expect([texture.magFilter, texture.minFilter, texture.generateMipmaps]).toEqual([
      LinearFilter,
      LinearFilter,
      false,
    ]);
    // TR04's lava flames: 32-bit images (the game's load rules in the shader); some of their frames 16-bit (0325)
    expect(((await (entity as any).texture('0318')) as Texture).userData['nfs2Image32']).toBeTrue();
    expect(((await (entity as any).texture('0325')) as Texture).userData['nfs2Image32']).toBeFalse();
    entity.dispose();
  });

  it("keeps the game's sky hidden when the viewer's was chosen before it was loaded", async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const entity = new Nfs2TrackMapEntity(new MapGraph(node), { source: {} as any, texturesPath: null });
    (entity as any)._world = { addEntity: () => {} };
    (entity.textureLoader as any).loadAsync = async () => new Texture();
    entity.setSceneOption('sky', 'viewer');
    await (entity as any).loadSky({
      images: { sky: 's.png', clouds: 'c.png', band: 'b.png' },
      band_depth: 0,
      cloud: null,
    });
    const sky: Mesh = (entity as any).sky;
    // gg-web-engine gives the meshes their entities' visibility again (an entity added, its parent shown)
    entity.updateVisibility();
    expect(sky.visible).toBe(false);
    entity.setSceneOption('sky', 'game');
    expect(sky.visible).toBe(true);
    // around the camera at once: `updateView` from a scene's onBeforeRender, after three updated the matrices
    const camera = new PerspectiveCamera();
    camera.position.set(10, 20, 3);
    camera.updateMatrixWorld();
    entity.updateView(camera, 600);
    expect(new Vector3().setFromMatrixPosition(sky.matrixWorld).toArray()).toEqual([10, 20, 3]);
    (entity as any)._world = null;
    entity.dispose();
  });
});
