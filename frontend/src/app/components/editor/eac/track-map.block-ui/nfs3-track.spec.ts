import {
  NFS3_TRACK_ADAPTER,
  nfs3AreaShapes,
  nfs3BlockProps,
  nfs3HandleArea,
  nfs3HandlePanels,
  Nfs3RoutePoint,
} from './nfs3-track';
import { Camera, PerspectiveCamera, Texture } from 'three';
import { nfs3LightGlow } from '../../../../../nfs-three-lib/nfs3-track-map-entity';

// 10 slices along +z, 6 m apart, the right vector +x; borders 5 / 7 m, 1 lane each way 3 m wide
function route(): Nfs3RoutePoint[] {
  return Array.from({ length: 10 }, (_, i) => ({
    position: { x: 0, y: 0, z: i * 6 },
    orientation: 0,
    right: { x: 2, y: 0, z: 0 },
    left_border: 5,
    right_border: 7,
    lanes: { left: 1, right: 1 },
    left_lane_width: 3,
    right_lane_width: 3,
  }));
}

// 2 blocks (8 and 2 slices) with an extra object each, a light in block 1
function frd() {
  const xobj = (x: number, z: number) => ({ cross_type: 4, cross_no: 0, data: { data: { pt_ref: { x, y: 0, z } } } });
  return {
    blocks: [
      { position: { x: 0, y: 0, z: 20 }, num_start_pos: 0, positions: Array(8).fill({}), xobj: [{}], vertices: [] },
      {
        position: { x: 0, y: 0, z: 54 },
        num_start_pos: 8,
        positions: Array(2).fill({}),
        xobj: [],
        vertices: [{ x: 1, y: 0, z: 55 }],
        lightsrc: [{ position: { x: 0, y: 3, z: 47 } }],
      },
    ],
    extraobject_blocks: [[xobj(1, 13)], [], [], [], [], [], [], [], [xobj(0, 50)]],
  };
}

describe('NFS3 track', () => {
  it("outlines the slice's block between the borders, the slice across the road, posts at its lanes and borders", () => {
    const shapes = nfs3AreaShapes(route(), 3)!;
    // the right borders of slices 0..8, back along the left ones, closed
    expect(shapes.outline.length).toBe(19);
    expect(shapes.outline[0]).toEqual({ x: 7, y: 0, z: 0 });
    expect(shapes.outline[8]).toEqual({ x: 7, y: 0, z: 48 });
    expect(shapes.outline[9]).toEqual({ x: -5, y: 0, z: 48 });
    expect(shapes.slice.map(p => p.x)).toEqual([-5, 0, 7]);
    expect(shapes.posts.map(p => [p.kind, p.position.x])).toEqual([
      ['verge', -3],
      ['verge', 3],
      ['barrier', -5],
      ['barrier', 7],
    ]);
    // the last block's far end is the first slice
    expect(nfs3AreaShapes(route(), 9)!.outline.length).toBe(7);
    expect(nfs3AreaShapes([], 0)).toBeNull();
  });

  it('gives a handle the nearest slice of its block', () => {
    const data = frd();
    expect(nfs3HandleArea(route(), data, 'road_point', '7')).toBe(7);
    expect(nfs3HandleArea(route(), data, 'terrain_vertex', '1/0')).toBe(9);
    expect(nfs3HandleArea(route(), data, 'light', '1/0')).toBe(8);
    // an object of chunk 0 (block 0) at z 13: slice 2
    expect(nfs3HandleArea(route(), data, 'prop', '0/0')).toBe(2);
    // the track-wide chunk's object goes to the nearest block (1)
    expect(nfs3HandleArea(route(), data, 'prop', '8/0')).toBe(8);
  });

  it("lists the block's extra objects and shows an object's header, placement and reference", () => {
    const data = frd();
    expect(nfs3BlockProps(data, 5)).toEqual([{ id: '0/0', label: 'Object 0 of chunk 0, static' }]);
    expect(nfs3BlockProps(data, 8)).toEqual([]);
    expect(nfs3HandlePanels(data, 'prop', '0/0').map(p => p.path)).toEqual([
      'extraobject_blocks/0/0',
      'extraobject_blocks/0/0/data/data',
      'blocks/0/xobj/0',
    ]);
    expect(nfs3HandlePanels(data, 'light', '1/0')).toEqual([
      { title: 'Light source 0 of block 1', path: 'blocks/1/lightsrc/0', fields: ['position', 'type'] },
    ]);
    expect(nfs3HandlePanels(data, 'sound', '1/0')[0].fields).toEqual(['position', 'sound', 'mode']);
    expect(nfs3HandlePanels(data, 'road_point', '3')).toEqual([]);
    expect(nfs3HandlePanels(data, 'ai_line', '3')).toEqual([]);
    // an AI line point is on its slice
    expect(nfs3HandleArea(route(), data, 'ai_line', '9')).toBe(9);
  });

  it('draws a light glow as nfs3.exe: faded with the depth, blinking by the sim tick', () => {
    let time = 0;
    const glow = nfs3LightGlow(
      {
        name: 'light',
        position: { x: 0, y: 0, z: 0 },
        rotation: { x: 0, y: 0, z: 0, w: 1 },
        color: '#ff0000',
        alpha: 1,
        size: 4,
        blink_bit: 6,
        blink_phase: 0,
      } as any,
      new Texture(),
      () => time,
    );
    // a square of half diagonal 0.025 x size per unit of depth
    expect(glow.scale.x).toBeCloseTo(Math.SQRT2 * 0.1);
    const camera = new PerspectiveCamera();
    camera.position.set(0, 0, 128);
    camera.updateMatrixWorld();
    glow.updateMatrixWorld();
    const render = () =>
      glow.onBeforeRender(null as any, null as any, camera as Camera, null as any, null as any, null as any);
    render();
    expect(glow.material.color.r).toBeCloseTo(0.5, 3);
    expect(glow.material.color.g).toBe(0);
    // bit 6 of the sim tick (64 per second) set: dark for a second
    time = 1.5;
    render();
    expect(glow.material.color.r).toBe(0);
    time = 2.2;
    render();
    expect(glow.material.color.r).toBeCloseTo(0.5, 3);
    // beyond 256 m: not drawn
    camera.position.set(0, 0, 300);
    camera.updateMatrixWorld();
    render();
    expect(glow.material.color.r).toBe(0);
  });

  it('is exported in chunks, the road from the whole-track files', () => {
    expect(NFS3_TRACK_ADAPTER.chunkExport).toBeTrue();
    expect(NFS3_TRACK_ADAPTER.loadLayout).toBeDefined();
    expect(NFS3_TRACK_ADAPTER.pointsPerChunk).toBe(8);
  });
});
