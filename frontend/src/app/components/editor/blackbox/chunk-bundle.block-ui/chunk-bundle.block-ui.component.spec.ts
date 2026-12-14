import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { byteSize, chunkKind, chunkName, ChunkBundleBlockUiComponent } from './chunk-bundle.block-ui.component';
import { MainService } from '../../../../services/main.service';
import { keepLazyLabel } from '../../../../utils/lazy';
import { ChangesService } from '../../../../services/changes.service';

const block = (className: string, description: string, fields: any[] = []): any => ({
  block_class_mro: `${className}__ChunkBlock__DeclarativeCompoundBlock__CompoundBlock__DataBlock`,
  block_description: description,
  fields,
});

const HEADER = block('Nfs6Ps2SolidPackHeader', 'Mesh pack header: path of the pack in the development tools');
const MESH = block('Nfs6Ps2Mesh', 'Mesh: header, textures, draw groups and VIF data');
const MESH_PACK = block('Nfs6Ps2SolidPack', 'Mesh pack (Black Box "solid list"): a header and meshes', [
  { name: 'sub_chunks', schema: { child_schema: { possible_resource_schemas: [HEADER, MESH] } } },
]);
const CHUNKS = [
  block('ZeroChunk', 'Padding chunk with id 0: filler between meaningful chunks'),
  MESH_PACK,
  block('Nfs6Ps2CollisionVolumes', 'Collision volumes: convex polyhedra for V-Clip collision tests'),
  block('UnknownChunk', 'A chunk not decoded by the parser: header + raw payload'),
];
const SCHEMA: any = {
  block_class_mro: 'Nfs6Ps2ModelBundle__Nfs6Ps2ChunkBundle__DeclarativeCompoundBlock__CompoundBlock__DataBlock',
  block_description: 'Bundle of models',
  fields: [{ name: 'chunks', schema: { child_schema: { possible_resource_schemas: CHUNKS } } }],
};

const stub = (chunkId: number, length: number, label?: string) => ({
  chunk_id: chunkId,
  chunk_length: length,
  __lazy__: true,
  ...(label ? { __label__: label } : {}),
});

describe('ChunkBundleBlockUiComponent', () => {
  let fixture: ComponentFixture<ChunkBundleBlockUiComponent>;
  let component: ChunkBundleBlockUiComponent;
  let appendChanges: jasmine.Spy;

  const setup = (schema: any, data: any) => {
    fixture = TestBed.createComponent(ChunkBundleBlockUiComponent);
    component = fixture.componentInstance;
    component.resourceId = 'INGAMEB.BUN';
    component.resourceSchema = schema;
    component.resourceData = data;
  };

  beforeEach(async () => {
    appendChanges = jasmine.createSpy('appendChanges').and.returnValue(Promise.resolve());
    await TestBed.configureTestingModule({
      imports: [ChunkBundleBlockUiComponent],
      providers: [
        {
          provide: MainService,
          useValue: {
            ensureLoaded: () => Promise.resolve(),
            api: {},
            reveal$: new BehaviorSubject<string | null>(null),
          },
        },
        {
          provide: ChangesService,
          useValue: {
            change$: new Subject(),
            appendChanges,
            subscribeComponent: () => {},
            unsubscribeComponent: () => {},
          },
        },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    setup(SCHEMA, {
      chunks: [
        { choice_index: 3, data: stub(0x80034008, 92000) },
        { choice_index: 1, data: stub(0x80034000, 48000, 'eLabInGame') },
        { choice_index: 0, data: stub(0, 100) },
        { choice_index: 0, data: stub(0, 100) },
        {
          choice_index: 1,
          data: {
            chunk_id: 0x80034000,
            chunk_length: 318000,
            sub_chunks: [{ choice_index: 0, data: { file_path: '..\\Psx2\\CD\\GLOBAL\\CHARACTERSA.BIN\0\0' } }],
          },
        },
        { choice_index: 2, data: stub(0x80034020, 21000) },
      ],
    });
  });

  it('lists the chunks but the padding, named by their header with their kind, the first with an editor selected', () => {
    expect(component.entries.map(e => e.index)).toEqual([1, 4, 5]);
    expect(component.entries.map(e => component.entryLabel(e.value, e.index))).toEqual([
      'eLabInGame',
      'CHARACTERSA',
      'Collision volumes',
    ]);
    expect(component.entries.map(e => component.entryDetail(e.value))).toEqual([
      'Mesh pack · 47 KB',
      'Mesh pack · 311 KB',
      '21 KB',
    ]);
    expect(component.selectedValue && component.selectedValue[0]).toBe(1);
  });

  it('makes the rows of the list once: label, detail, icon, loading, the first and last not moved past the end', () => {
    const rows = component.rows;
    expect(rows.map(r => [r.key, r.label, r.detail, r.iconDimmed, r.disabledActions])).toEqual([
      [1, 'eLabInGame', 'Mesh pack · 47 KB', true, ['up']],
      [4, 'CHARACTERSA', 'Mesh pack · 311 KB', false, []],
      [5, 'Collision volumes', '21 KB', true, ['down']],
    ]);
    expect(component.rows).toBe(rows);
    expect(component.rowActions.map(a => a.id)).toEqual(['up', 'down', 'remove']);
  });

  it('lists the undecoded chunks on demand, with their id', () => {
    expect(component.collapsedEntriesCount).toBe(1);
    component.selectedValue = [5, component.allEntries[5]];
    component.toggleCollapsedEntries();
    expect(component.entries.map(e => e.index)).toEqual([0, 1, 4, 5]);
    expect(component.entryLabel(component.allEntries[0], 0)).toBe('Undecoded chunk');
    expect(component.entryDetail(component.allEntries[0])).toBe('0x80034008 · 90 KB');
    component.selectedValue = [0, component.allEntries[0]];
    component.toggleCollapsedEntries();
    // the selected chunk hidden again: the one shown before it is selected
    expect(component.entries.map(e => e.index)).toEqual([1, 4, 5]);
    expect(component.selectedValue && component.selectedValue[0]).toBe(1);
  });

  it('lists the contents of a pack, titled by its header', () => {
    setup(MESH_PACK, {
      chunk_id: 0x80034000,
      sub_chunks: [
        { choice_index: 0, data: { file_path: '..\\Psx2\\eLabInGame.bin\0' } },
        { choice_index: 1, data: stub(0x80034002, 3000, 'ROCKET') },
      ],
    });
    expect(component.entriesField).toBe('sub_chunks');
    expect(component.archiveTitle).toBe('Mesh pack · eLabInGame');
    expect(component.entries.map(e => component.entryLabel(e.value, e.index))).toEqual(['Mesh pack header', 'ROCKET']);
    expect(component.selectedValue && component.selectedValue[0]).toBe(1);
    expect(component.entryResource(1, component.allEntries[1])).toEqual(
      jasmine.objectContaining({ id: 'INGAMEB.BUN__sub_chunks/1', name: 'Mesh · ROCKET' }),
    );
  });

  it('moves a chunk past the next one shown, the hidden ones between them in place', () => {
    expect(component.neighbourIndex(1, 1)).toBe(4);
    expect(component.neighbourIndex(1, -1)).toBeNull();
    component.moveItemDown(1);
    expect(appendChanges.calls.mostRecent().args[0]).toEqual(
      jasmine.objectContaining({ op: 'array_swap', id: 'INGAMEB.BUN__chunks', indexA: 1, indexB: 4 }),
    );
  });
});

describe('chunk labels', () => {
  it('names the kind by the first phrase of the description', () => {
    expect(chunkKind(CHUNKS[1])).toBe('Mesh pack');
    expect(chunkKind(CHUNKS[2])).toBe('Collision volumes');
    expect(chunkKind(CHUNKS[3])).toBe('Undecoded chunk');
    expect(chunkKind(block('Nfs6Ps2CarTypeInfos', 'Car types table (GLOBAL/GLOBALB.LZC chunk 0x34600)'))).toBe(
      'Car types table',
    );
  });

  it('takes a name from a header only, not from another first sub-chunk', () => {
    const data = { sub_chunks: [{ choice_index: 0, data: { name: 'TRACK\0\0\0' } }] };
    expect(chunkName(MESH_PACK, data)).toBe('TRACK');
    expect(chunkName(MESH_PACK, { sub_chunks: [{ choice_index: 1, data: { name: 'CS_SMOKEBOMB' } }] })).toBeNull();
  });

  it('keeps the name the backend gave an unloaded chunk once it is loaded', () => {
    const data: any = stub(0x80034000, 100, 'eLabInGame');
    keepLazyLabel(data);
    for (const key of Object.keys(data)) delete data[key];
    Object.assign(data, { chunk_id: 0x80034000, sub_chunks: [{ choice_index: 1, data: stub(0x80034002, 10) }] });
    expect(chunkName(MESH_PACK, data)).toBe('eLabInGame');
    expect(chunkName(MESH_PACK, {})).toBeNull();
  });

  it('gives sizes in bytes, KB, MB', () => {
    expect([byteSize(680), byteSize(92000), byteSize(4.9e6)]).toEqual(['680 B', '90 KB', '4.7 MB']);
  });
});
