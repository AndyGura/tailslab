import {
  NFS3_TRACK_ADAPTER,
  nfs3AreaShapes,
  nfs3BlockProps,
  nfs3HandleArea,
  nfs3HandlePanels,
  Nfs3RoutePoint,
} from './nfs3-track';
import { ChangeDetectorRef, reflectComponentType, SimpleChange } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { Nfs3TrackAreaComponent } from './nfs3-track-area/nfs3-track-area.component';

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

  it('is exported in chunks, the road from the whole-track files', () => {
    expect(NFS3_TRACK_ADAPTER.chunkExport).toBeTrue();
    expect(NFS3_TRACK_ADAPTER.loadLayout).toBeDefined();
    expect(NFS3_TRACK_ADAPTER.pointsPerChunk).toBe(8);
  });

  it("finds the area in the viewer's own slices, not in those of a track another viewer loaded last", async () => {
    // tab B's track loaded after tab A's: its slices 1 km away along +x, its slice 8 farther on
    const other = route().map((p, i) => ({ ...p, position: { x: 1000, y: 0, z: i === 8 ? 200 : i * 6 } }));
    spyOn(window, 'fetch').and.resolveTo(new Response(JSON.stringify({ chunks: [], points: other, closed: true })));
    await NFS3_TRACK_ADAPTER.loadLayout!(['b/track_route.json']);
    const own = route();
    const layout = { chunkPositions: [], splinePoints: own, isClosed: true };
    const shapes = NFS3_TRACK_ADAPTER.areaShapes!(frd(), 3, own, layout)!;
    expect(shapes.slice.map(p => p.x)).toEqual([-5, 0, 7]);
    // the light at z 47 of block 1: its slice 8 (z 48) of the viewer's own route
    expect(NFS3_TRACK_ADAPTER.handleArea!(frd(), 'light', '1/0', layout)).toBe(8);
  });
});

describe('Nfs3TrackAreaComponent linked files', () => {
  let component: Nfs3TrackAreaComponent;
  let retrieved: string[];
  // the files the backend reads for the track (automatic): COL A, SPEEDSF.BIN
  const automatic = [
    { key: 'nfs3_track_col', path: '/g/A.COL' },
    { key: 'nfs3_track_speeds', path: '/g/SPEEDSF.BIN' },
    { key: 'nfs3_track_sounds', path: null },
  ];

  beforeEach(() => {
    retrieved = [];
    TestBed.configureTestingModule({
      providers: [
        {
          provide: MainService,
          useValue: {
            api: {
              linkedFiles: async () => automatic,
              // a COL of one collision_data extrablock whose records name their file
              retrieveValue: async (id: string) => {
                retrieved.push(id);
                if (id.endsWith('num_extrablocks')) {
                  return 1;
                }
                if (id.endsWith('type')) {
                  return 'collision_data';
                }
                if (id.endsWith('num_data_records')) {
                  return 10;
                }
                if (id.endsWith('speeds')) {
                  return [10, 20, 30];
                }
                if (id.endsWith('lanes')) {
                  return [];
                }
                return { file: id.split('__')[0] };
              },
            },
          },
        },
        { provide: ChangesService, useValue: { change$: new Subject<string>() } },
        { provide: ChangeDetectorRef, useValue: { markForCheck: () => {} } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new Nfs3TrackAreaComponent());
  });

  async function settle() {
    for (let i = 0; i < 20; i++) {
      await new Promise(resolve => setTimeout(resolve));
    }
  }

  it('reads the slice of the COL picked in Linked files, none with None', async () => {
    expect(reflectComponentType(Nfs3TrackAreaComponent)!.inputs.map(x => x.templateName)).toContain('linkedFiles');
    component.resourceId = 'TR00.FRD';
    component.splineIndex = 3;
    await component.ngOnChanges({ resourceId: new SimpleChange(undefined, 'TR00.FRD', true) });
    await settle();
    expect(component.slice?.record['file']).toContain('A.COL');
    expect(component.aiSpeed).toBe(20);
    // B.COL picked, no SPEEDSF.BIN (None)
    const picked = [
      { key: 'nfs3_track_col', path: '/g/B.COL' },
      { key: 'nfs3_track_speeds', path: null },
      { key: 'nfs3_track_sounds', path: null },
    ];
    (component as any).linkedFiles = picked;
    await component.ngOnChanges({ linkedFiles: new SimpleChange(undefined, picked, false) });
    await settle();
    expect(component.slice?.record['file']).toContain('B.COL');
    expect(component.aiSpeed).toBeNull();
    // the panel giving the same files again reads nothing again
    retrieved = [];
    (component as any).linkedFiles = [...picked];
    await component.ngOnChanges({ linkedFiles: new SimpleChange(picked, [...picked], false) });
    await settle();
    expect(retrieved.filter(id => id.endsWith('num_extrablocks'))).toEqual([]);
  });
});
