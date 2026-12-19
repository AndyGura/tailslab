import { of } from 'rxjs';
import { BlockActionsComponent } from './block-actions.component';
import { Resource } from '../../types';

describe('BlockActionsComponent import guide', () => {
  function setUp(showGuide: boolean, dialogResult: any, importGuide: string | null = 'orip_obj') {
    const api = {
      getGeneralConfig: jasmine.createSpy('getGeneralConfig').and.resolveTo({ show_orip_import_guide: showGuide }),
      patchGeneralConfig: jasmine.createSpy('patchGeneralConfig').and.resolveTo({}),
      selectDirectoryDialog: jasmine.createSpy('selectDirectoryDialog').and.resolveTo('/models/orip0'),
    };
    const mainService = { api, deserializeResource: jasmine.createSpy('deserializeResource').and.resolveTo(null) };
    const dialog = { open: jasmine.createSpy('open').and.returnValue({ afterClosed: () => of(dialogResult) }) };
    const component = new BlockActionsComponent(
      mainService as any,
      { markForCheck: () => {} } as any,
      {} as any,
      { open: () => {} } as any,
      dialog as any,
    );
    component.resource = {
      id: 'car.CFM__children/0/item/data',
      schema: {
        block_class_mro: 'OripGeometry',
        serialization: { is_directory: true, reversible: true, import_guide: importGuide },
      },
    } as unknown as Resource;
    return { component, api, mainService, dialog };
  }

  it('shows the guide, then imports the picked folder', async () => {
    const { component, api, mainService, dialog } = setUp(true, { proceed: true, dontShowAgain: false });
    await component.deserialize();
    expect(dialog.open).toHaveBeenCalled();
    expect(api.patchGeneralConfig).not.toHaveBeenCalled();
    expect(mainService.deserializeResource).toHaveBeenCalledWith('car.CFM__children/0/item/data', ['/models/orip0']);
  });

  it('stops the import when the guide is cancelled', async () => {
    const { component, api, mainService } = setUp(true, { proceed: false, dontShowAgain: false });
    await component.deserialize();
    expect(api.selectDirectoryDialog).not.toHaveBeenCalled();
    expect(mainService.deserializeResource).not.toHaveBeenCalled();
  });

  it('turns the guide off with "Don\'t show this again"', async () => {
    const { component, api } = setUp(true, { proceed: true, dontShowAgain: true });
    await component.deserialize();
    expect(api.patchGeneralConfig).toHaveBeenCalledWith({ show_orip_import_guide: false });
    expect(api.selectDirectoryDialog).toHaveBeenCalled();
  });

  it('skips the guide once it is turned off, and for imports without one', async () => {
    for (const [showGuide, importGuide] of [
      [false, 'orip_obj'],
      [true, null],
    ] as [boolean, string | null][]) {
      const { component, api, dialog } = setUp(showGuide, undefined, importGuide);
      await component.deserialize();
      expect(dialog.open).not.toHaveBeenCalled();
      expect(api.selectDirectoryDialog).toHaveBeenCalled();
    }
  });
});

describe('BlockActionsComponent export', () => {
  // the name the save dialog is opened with
  async function suggestedName(id: string, serialization: any): Promise<string> {
    const api = { saveFileDialog: jasmine.createSpy('saveFileDialog').and.resolveTo(null) };
    const component = new BlockActionsComponent(
      { api } as any,
      { markForCheck: () => {} } as any,
      {} as any,
      { open: () => {} } as any,
      {} as any,
    );
    component.resource = { id, schema: { serialization } } as unknown as Resource;
    await component.serialize();
    return api.saveFileDialog.calls.mostRecent().args[0];
  }

  it('suggests the name of a folder export without a slash after it', async () => {
    expect(await suggestedName('/games/nfsu2/CARS/350Z/GEOMETRY.BIN', { is_directory: true })).toBe('GEOMETRY.BIN');
  });

  it('suggests the name of a file export with its suffix', async () => {
    expect(
      await suggestedName('/games/nfsu/FRONTEND/FONT.FFN', { is_directory: false, output_file_name_suffix: '.fnt' }),
    ).toBe('FONT.FFN.fnt');
  });
});

describe('BlockActionsComponent import of a block without one', () => {
  it('tells it is not implemented and offers a GitHub issue naming the format', () => {
    const dialog = { open: jasmine.createSpy('open') };
    const component = new BlockActionsComponent(
      { api: {} } as any,
      { markForCheck: () => {} } as any,
      {} as any,
      { open: () => {} } as any,
      dialog as any,
    );
    component.resource = {
      id: '/games/nfs2/GAMEDATA/CARMODEL/PC/LOG.GEO',
      schema: {
        block_class_mro: 'GeoGeometry__DeclarativeCompoundBlock',
        serialization: { file_type: '3D files directory' },
      },
    } as unknown as Resource;
    component.showImportNotImplemented();
    const data = dialog.open.calls.mostRecent().args[1].data;
    expect(data.title).toBe('Deserialize from 3D files directory');
    expect(data.issueTitle).toBe('Import of GeoGeometry from 3D files directory');
    // the file's extension, not its path
    expect(data.issueBody).toContain('(in .GEO files)');
    expect(data.issueBody).not.toContain('games');
  });
});
