import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { BehaviorSubject, Subject } from 'rxjs';
import { ArchiveBlockUiComponent } from './archive.block-ui.component';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { OpenFilesService } from '../../../../services/open-files.service';
import { LinkedFilesComponent } from '../../common/linked-files/linked-files.component';
import { LinkedFile } from '../../../../services/api/api-types';

const IMAGE: any = { block_class_mro: 'Bitmap8Bit__EacImage__DeclarativeCompoundBlock', fields: [] };
const SCHEMA: any = {
  block_class_mro: 'ShpiBlock__ArchiveBlock__CompoundBlock__DataBlock',
  block_description: 'Archive of images',
  fields: [
    { name: 'num_items', schema: { block_class_mro: 'IntegerBlock__DataBlock' } },
    {
      name: 'children',
      schema: {
        child_schema: {
          fields: [
            { name: 'alias', schema: {} },
            {
              name: 'item',
              schema: { block_class_mro: 'DelegateBlock__DataBlock', possible_resource_schemas: [IMAGE] },
            },
          ],
        },
      },
    },
  ],
};
const SKY_SETTINGS: LinkedFile = {
  key: 'eac_sky_settings',
  label: 'Sky settings',
  description: 'The sky settings next to the texture archive',
  folder: false,
  optional: false,
  found: '/g/TRK001/3TR00.HRZ',
  options: ['/g/TRK001/3TR00.HRZ'],
  picked: null,
  path: '/g/TRK001/3TR00.HRZ',
} as LinkedFile;

describe('ArchiveBlockUiComponent', () => {
  let fixture: ComponentFixture<ArchiveBlockUiComponent>;
  let component: ArchiveBlockUiComponent;
  let linkedFiles: jasmine.Spy;

  beforeEach(async () => {
    linkedFiles = jasmine.createSpy('linkedFiles').and.returnValue(Promise.resolve([SKY_SETTINGS]));
    await TestBed.configureTestingModule({
      imports: [ArchiveBlockUiComponent],
      providers: [
        {
          provide: MainService,
          useValue: {
            ensureLoaded: () => Promise.resolve(),
            fileResource: () => null,
            api: { linkedFiles },
            reveal$: new BehaviorSubject<string | null>(null),
          },
        },
        {
          provide: ChangesService,
          useValue: {
            change$: new Subject(),
            subscribeComponent: () => {},
            unsubscribeComponent: () => {},
          },
        },
        {
          provide: OpenFilesService,
          useValue: { tabs$: new Subject(), unsaved$: new Subject(), tab: () => null, isUnsaved: () => false },
        },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(ArchiveBlockUiComponent);
    component = fixture.componentInstance;
    component.resourceId = 'g%2FTRK001%2FTR000.QFS__data';
    component.resourceSchema = SCHEMA;
    component.resourceData = { num_items: 1, children: [{ alias: 'ga00', item: { choice_index: 0, data: {} } }] };
  });

  const panel = () => fixture.debugElement.query(By.directive(LinkedFilesComponent));

  it("shows the archive's linked files (a track's sky files) with its own fields, to be picked there", async () => {
    component.selectedValue = '___headers___';
    fixture.detectChanges();
    await fixture.whenStable();
    expect(panel()).withContext('the linked files panel').not.toBeNull();
    expect(panel().componentInstance.resourceId).toBe('g%2FTRK001%2FTR000.QFS__data');
    expect(linkedFiles).toHaveBeenCalledWith('g%2FTRK001%2FTR000.QFS__data');
  });

  it("titles an archive by its class, a subclass without a title of its own by its base class's", () => {
    expect(component.archiveTitle).toBe('SHPI images');
    component.resourceSchema = { ...SCHEMA, block_class_mro: 'NfsuModelBundle__NfsuChunkBundle__DataBlock' };
    expect(component.archiveTitle).toBe('Bundle of models');
    component.resourceSchema = {
      ...SCHEMA,
      block_class_mro: 'NfsuTrackBundle__BlackBoxWorldSpatialEditable__NfsuChunkBundle__DataBlock',
    };
    expect(component.archiveTitle).toBe('Chunk bundle');
    component.resourceSchema = { ...SCHEMA, block_class_mro: 'SomeArchive__ArchiveBlock__DataBlock' };
    expect(component.archiveTitle).toBe('SomeArchive');
  });

  it('shows no linked files panel when its host shows one of its own (linkedFilesPanel false)', async () => {
    component.linkedFilesPanel = false;
    component.selectedValue = '___headers___';
    fixture.detectChanges();
    await fixture.whenStable();
    expect(panel()).toBeNull();
    expect(linkedFiles).not.toHaveBeenCalled();
  });
});
