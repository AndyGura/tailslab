import {
  tnfsAreaShapes,
  tnfsChunkProps,
  tnfsHandleArea,
  tnfsHandlePanels,
  tnfsLaneOverlays,
  tnfsLanePositions,
  tnfsTerrainRow,
} from './tnfs-track';
import { findTrackMapAdapter, TNFS_PSX_TRACK_ADAPTER, TNFS_TRACK_ADAPTER } from './track-map-adapters';
import { ChangeDetectorRef, SimpleChange } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { TnfsTrackAreaComponent } from './tnfs-track-area/tnfs-track-area.component';
import { MapGraph } from '@gg-web-engine/core';
import { MeshBasicMaterial, Texture } from 'three';
import { TnfsTrackMapEntity } from '../../../../../nfs-three-lib/tnfs-track-map-entity';

// A straight open track of 2 chunks along +z, road points 6.25 apart, heading 0 (the right side is +x). Every terrain
// row: A0 on the road point, A1..A5 1 m apart to the right, A6..A10 2 m apart to the left
function tri(loopChunk = 0) {
  const offset = (x: number) => ({ x, y: 0, z: 0 });
  const row = [offset(0), ...Array(5).fill(offset(1)), ...Array(5).fill(offset(-2))];
  return {
    loop_chunk: loopChunk,
    road_spline: Array.from({ length: 8 }, (_, i) => ({
      position: { x: 0, y: 0, z: i * 6.25 },
      side_normal: { x: 0.5, y: 0, z: 0 },
      left_verge: 4,
      right_verge: 5,
      left_barrier: 7,
      right_barrier: 8,
      num_lanes: [1, 1],
    })),
    terrain: [0, 1].map(() => ({ rows: [row, row, row, row] })),
    prop_descr: [{ type: 'model' }, { type: 'two_sided_bitmap' }],
    props: [
      { road_point_idx: 1, prop_descr_idx: 1 },
      { road_point_idx: 5, prop_descr_idx: 0 },
      { road_point_idx: 3, prop_descr_idx: 2 },
      { road_point_idx: -1, prop_descr_idx: 0 },
    ],
  };
}

describe('TNFS track', () => {
  it('chains the terrain row offsets from the road point: A1..A5 and A6..A10 out from A0', () => {
    const row = tnfsTerrainRow(tri(), 1, 2);
    expect(row.length).toBe(11);
    expect(row[0]).toEqual({ x: 0, y: 0, z: 37.5 });
    expect(row[5].x).toBe(5);
    expect(row[10].x).toBe(-10);
  });

  it('outlines the chunk to the next one, the road point across the road, posts at its verges and barriers', () => {
    const shapes = tnfsAreaShapes(tri(), 2)!;
    // across row 0, the right edge of rows 1..3, back across the next chunk's first row, the left edge, closed
    expect(shapes.outline.length).toBe(29);
    expect(shapes.outline[0]).toEqual({ x: -10, y: 0, z: 0 });
    expect(shapes.outline[10]).toEqual({ x: 5, y: 0, z: 0 });
    expect(shapes.outline[13]).toEqual({ x: 5, y: 0, z: 18.75 });
    expect(shapes.outline[14]).toEqual({ x: 5, y: 0, z: 25 });
    expect(shapes.outline[24]).toEqual({ x: -10, y: 0, z: 25 });
    expect(shapes.outline[27]).toEqual({ x: -10, y: 0, z: 6.25 });
    expect(shapes.outline[28]).toEqual(shapes.outline[0]);
    // from the left edge to the right one
    expect(shapes.slice.map(p => p.x)).toEqual([-10, -8, -6, -4, -2, 0, 1, 2, 3, 4, 5]);
    expect(shapes.posts.map(p => [p.kind, p.position.x])).toEqual([
      ['verge', -4],
      ['verge', 5],
      ['barrier', -7],
      ['barrier', 8],
    ]);
  });

  it('ends the last chunk of an open track at its own rows, of a circuit at the first chunk', () => {
    expect(tnfsAreaShapes(tri(), 7)!.outline.length).toBe(27);
    const circuit = tnfsAreaShapes(tri(2), 7)!;
    expect(circuit.outline.length).toBe(29);
    expect(circuit.outline[14].z).toBe(0);
    expect(tnfsAreaShapes(tri(), 8)).toBeNull();
  });

  it('gives the road point of a road point, a terrain vertex and a prop', () => {
    expect(tnfsHandleArea(tri(), 'road_point', '6')).toBe(6);
    expect(tnfsHandleArea(tri(), 'terrain_vertex', '1/3/10')).toBe(7);
    expect(tnfsHandleArea(tri(), 'prop', '1')).toBe(5);
    expect(tnfsHandleArea(tri(), 'polygon', '1')).toBeNull();
  });

  it('lists the props anchored in the chunk, with the description the game takes (modulo the count)', () => {
    expect(tnfsChunkProps(tri(), 2)).toEqual([
      { id: '0', label: '#0 two sided bitmap, road point 1' },
      { id: '2', label: '#2 model, road point 3' },
    ]);
    expect(tnfsChunkProps(tri(), 4).map(p => p.id)).toEqual(['1']);
  });

  it('shows a prop with its description, a terrain vertex, and nothing for a road point (the area shows it)', () => {
    expect(tnfsHandlePanels(tri(), 'prop', '2')).toEqual([
      { title: 'Prop #2', path: 'props/2' },
      { title: 'Prop description 0', path: 'prop_descr/0' },
    ]);
    expect(tnfsHandlePanels(tri(), 'terrain_vertex', '1/3/10')).toEqual([
      { title: 'Terrain vertex A10', path: 'terrain/1/rows/3/10' },
    ]);
    expect(tnfsHandlePanels(tri(), 'road_point', '3')).toEqual([]);
  });

  it('places the lanes as ReNFS: the right verge / the lanes on the right wide, the edge lanes outside the road', () => {
    // 1 lane each way, a right verge of 5 m: lanes 2..5, 5 m wide, 2 and 5 at the edges
    expect(tnfsLanePositions(tri(), 3).map(l => [l.lane, l.position.x, l.edge])).toEqual([
      [2, -7.5, true],
      [3, -2.5, false],
      [4, 2.5, false],
      [5, 7.5, true],
    ]);
    const [lanes, edges] = tnfsLaneOverlays(tri());
    expect(lanes.lines.map(l => [l.points.length, l.closed])).toEqual([
      [8, false],
      [8, false],
    ]);
    expect(edges.lines.length).toBe(2);
    // a circuit's lanes go all around
    expect(tnfsLaneOverlays(tri(2))[0].lines.every(l => l.closed)).toBeTrue();
  });

  it('opens a PlayStation track with the textures its serializer writes next to the chunks, a PC one with its FAM', () => {
    const psx = findTrackMapAdapter('TnfsPsxTriMap__PsxCrcFooterMixin__TriMap__DeclarativeCompoundBlock');
    expect(psx).toBe(TNFS_PSX_TRACK_ADAPTER);
    expect(psx!.bundledTextures).toBeTrue();
    expect(psx!.textureArchive).toBeUndefined();
    // the PC track's editor otherwise
    expect(psx!.areaComponent).toBe(TNFS_TRACK_ADAPTER.areaComponent);
    expect(psx!.mapEntity).toBe(TNFS_TRACK_ADAPTER.mapEntity);
    const pc = findTrackMapAdapter('TriMap__DeclarativeCompoundBlock');
    expect(pc).toBe(TNFS_TRACK_ADAPTER);
    expect(pc!.textureArchive).toBe('tnfs_track_fam');
  });
});

describe('TnfsTrackAreaComponent textures', () => {
  let component: TnfsTrackAreaComponent;
  let appended: any[];

  beforeEach(() => {
    appended = [];
    TestBed.configureTestingModule({
      providers: [
        {
          provide: MainService,
          useValue: {
            api: {
              areaTextures: async () => ({
                terrain: { '4': 'background/1/B000', '20': 'background/6/C000' },
                fence: { '16': 'background/ga00' },
              }),
            },
          },
        },
        {
          provide: ChangesService,
          useValue: { change$: new Subject<string>(), appendChanges: async (c: any) => appended.push(c) },
        },
        { provide: ChangeDetectorRef, useValue: { markForCheck: () => {} } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new TnfsTrackAreaComponent());
  });

  it('shows the image of a texture id, picks another by its image', async () => {
    component.resourceId = 'AL1.TRI';
    component.data = { terrain: [{ texture_ids: [20, 4, 4, 4, 4, 20, 4, 4, 4, 4], fence: { texture_id: 16 } }] };
    component.textureUrl = path => `textures/${path}.png?t=1`;
    component.ngOnChanges({ resourceId: new SimpleChange(undefined, 'AL1.TRI', true) });
    await Promise.resolve();
    await Promise.resolve();
    expect(component.thumbnail('terrain', 20)).toBe('textures/background/6/C000.png?t=1');
    expect(component.thumbnail('fence', 16)).toBe('textures/background/ga00.png?t=1');
    expect(component.thumbnail('terrain', 7)).toBeNull();
    expect(component.textureChoices('terrain')).toEqual([4, 20]);
    component.togglePicker('terrain', 'terrain/0/texture_ids/0');
    expect(component.picker).toEqual({ group: 'terrain', path: 'terrain/0/texture_ids/0' });
    component.pick(4);
    expect(component.picker).toBeNull();
    expect(appended.length).toBe(1);
    expect(appended[0]).toEqual(
      jasmine.objectContaining({ op: 'set', id: 'AL1.TRI__terrain/0/texture_ids/0', oldValue: 20, newValue: 4 }),
    );
    // no images before the textures are exported
    component.textureUrl = null;
    expect(component.thumbnail('terrain', 20)).toBeNull();
  });
});

describe('TnfsTrackMapEntity', () => {
  it('cuts out the see-through texels of the terrain (fences): they write no depth hiding the terrain behind', async () => {
    const node = { path: 'terrain_chunk_0', position: { x: 0, y: 0, z: 0 }, loadOptions: {} } as any;
    const track = TNFS_TRACK_ADAPTER.mapEntity!(new MapGraph(node), { source: {} as any, texturesPath: 't' });
    expect(track).toBeInstanceOf(TnfsTrackMapEntity);
    spyOn(track.textureLoader, 'loadAsync').and.callFake((async () => new Texture()) as any);
    const fence = track.getTerrainMaterial('ga00') as MeshBasicMaterial;
    expect(fence.alphaTest).toBe(0.5);
    expect((track.getTerrainMaterial('ga00', true) as MeshBasicMaterial).alphaTest).toBe(0.5);
    // a value given wins
    const given = new TnfsTrackMapEntity(new MapGraph(node), { source: {} as any, texturesPath: 't', alphaTest: 0.1 });
    spyOn(given.textureLoader, 'loadAsync').and.callFake((async () => new Texture()) as any);
    expect((given.getTerrainMaterial('ga00') as MeshBasicMaterial).alphaTest).toBe(0.1);
    await new Promise(resolve => setTimeout(resolve));
    track.dispose();
    given.dispose();
  });
});
