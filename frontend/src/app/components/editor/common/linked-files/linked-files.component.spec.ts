import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SimpleChange } from '@angular/core';
import { LINKED_FILE_AUTO, LINKED_FILE_NONE, LinkedFilesComponent, relativePath } from './linked-files.component';
import { MainService } from '../../../../services/main.service';
import { LinkedFile } from '../../../../services/api/api-types';
import { OpenFilesService } from '../../../../services/open-files.service';

const textures = (patch: Partial<LinkedFile> = {}): LinkedFile => ({
  key: 'nfs2_track_textures',
  label: 'Textures',
  description: 'The QFS of the track',
  folder: false,
  found: 'games/nfs2/TRACKS/PC/TR020.QFS',
  options: ['games/nfs2/TRACKS/PC/TR020.QFS', 'games/nfs2/TRACKS/PC/TR030.QFS'],
  picked: null,
  path: 'games/nfs2/TRACKS/PC/TR020.QFS',
  ...patch,
});

const select = (value: string) => ({ value }) as HTMLSelectElement;

describe('relativePath', () => {
  it('is relative to the folder up to 3 folders up', () => {
    expect(relativePath('games/nfs2/TRACKS/PC/TR020.QFS', 'games/nfs2/TRACKS/PC')).toBe('TR020.QFS');
    expect(relativePath('games/nfs2/RENDER/PC/DTEXTURE.FSH', 'games/nfs2/TRACKS/PC')).toBe(
      '../../RENDER/PC/DTEXTURE.FSH',
    );
    expect(relativePath('/a/b/c/d/e/x.fsh', '/a/f/g/h/i')).toBe('/a/b/c/d/e/x.fsh');
    expect(relativePath('other/x.fsh', 'games/nfs2')).toBe('other/x.fsh');
    expect(relativePath('games/nfs3/Audio/pc/alpirock.lin', 'games/nfs3/Audio/PC')).toBe('alpirock.lin');
  });
});

describe('LinkedFilesComponent', () => {
  let fixture: ComponentFixture<LinkedFilesComponent>;
  let component: LinkedFilesComponent;
  let api: { linkedFiles: jasmine.Spy; pickLinkedFile: jasmine.Spy; openFileDialog: jasmine.Spy };
  let openFile: jasmine.Spy;
  let files: OpenFilesService;

  beforeEach(async () => {
    api = {
      linkedFiles: jasmine.createSpy('linkedFiles').and.returnValue(Promise.resolve([textures()])),
      pickLinkedFile: jasmine
        .createSpy('pickLinkedFile')
        .and.callFake((_id: string, _key: string, path: string | null) =>
          Promise.resolve([textures({ picked: path, path: path === null ? textures().found : path || null })]),
        ),
      openFileDialog: jasmine
        .createSpy('openFileDialog')
        .and.returnValue(Promise.resolve(['C:\\games\\nfs2\\TRACKS\\PC\\TR050.QFS'])),
    };
    openFile = jasmine.createSpy('openFile').and.returnValue(Promise.resolve());
    files = new OpenFilesService();
    await TestBed.configureTestingModule({
      imports: [LinkedFilesComponent],
      providers: [
        { provide: MainService, useValue: { api, openFile } },
        { provide: OpenFilesService, useValue: files },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(LinkedFilesComponent);
    component = fixture.componentInstance;
    component.resourceId = 'games/nfs2/TRACKS/PC/TR02.TRK';
    component.ngOnChanges({ resourceId: new SimpleChange(undefined, component.resourceId, true) });
    await fixture.whenStable();
    fixture.detectChanges();
  });

  it('takes no room in the editor without linked files', async () => {
    expect(fixture.nativeElement.classList).not.toContain('empty');
    api.linkedFiles.and.returnValue(Promise.resolve([]));
    component.resourceId = 'games/nfs2/TRACKS/PC/TR020.QFS__children/0/item/data';
    component.ngOnChanges({ resourceId: new SimpleChange(undefined, component.resourceId, false) });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.nativeElement.classList).toContain('empty');
    expect(getComputedStyle(fixture.nativeElement).display).toBe('none');
  });

  it('lists the linked files of the resource, the found one automatic', () => {
    expect(api.linkedFiles).toHaveBeenCalledWith('games/nfs2/TRACKS/PC/TR02.TRK');
    const file = component.files[0];
    expect(component.selectValue(file)).toBe(LINKED_FILE_AUTO);
    expect(component.autoLabel(file)).toBe('Auto: TR020.QFS');
    expect(component.otherOptions(file)).toEqual(['games/nfs2/TRACKS/PC/TR030.QFS']);
    const options = Array.from(fixture.nativeElement.querySelectorAll('option')).map((x: any) => x.textContent.trim());
    expect(options).toEqual(['Auto: TR020.QFS', 'TR030.QFS', 'None']);
  });

  it('counts a file not found as missing, an optional one without a pick not', () => {
    const missing = textures({ found: null, path: null });
    const optional = textures({ key: 'location', found: null, path: null, optional: true });
    component.files = [missing, optional];
    expect(component.missingCount).toBe(1);
    expect(component.autoLabel(missing)).toBe('Auto: not found');
    expect(component.autoLabel(optional)).toBe('Auto: none');
  });

  it('picks a file, none, and automatic again, telling the host', async () => {
    const changed = jasmine.createSpy('changed');
    component.changed.subscribe(changed);
    const file = component.files[0];
    await component.onSelect(file, select('games/nfs2/TRACKS/PC/TR030.QFS'));
    expect(api.pickLinkedFile).toHaveBeenCalledWith(
      'games/nfs2/TRACKS/PC/TR02.TRK',
      'nfs2_track_textures',
      'games/nfs2/TRACKS/PC/TR030.QFS',
    );
    expect(changed).toHaveBeenCalledTimes(1);
    expect(component.files[0].picked).toBe('games/nfs2/TRACKS/PC/TR030.QFS');
    await component.onSelect(component.files[0], select(LINKED_FILE_NONE));
    expect(api.pickLinkedFile.calls.mostRecent().args[2]).toBe('');
    expect(component.selectValue(component.files[0])).toBe(LINKED_FILE_NONE);
    await component.onSelect(component.files[0], select(LINKED_FILE_AUTO));
    expect(api.pickLinkedFile.calls.mostRecent().args[2]).toBeNull();
    expect(changed).toHaveBeenCalledTimes(3);
  });

  it('shows the file read again when a pick is refused', async () => {
    api.pickLinkedFile.and.returnValue(Promise.reject('not a texture archive'));
    const element = select('games/nfs2/TRACKS/PC/TR030.QFS');
    await component.onSelect(component.files[0], element);
    expect(element.value).toBe(LINKED_FILE_AUTO);
  });

  it('picks a file of the file dialog, opened in the folder of the file read', async () => {
    await component.browse(component.files[0]);
    expect(api.openFileDialog).toHaveBeenCalledWith(false, [], 'games/nfs2/TRACKS/PC');
    expect(api.pickLinkedFile.calls.mostRecent().args[2]).toBe('C:/games/nfs2/TRACKS/PC/TR050.QFS');
    // a picked file which is not among the ones found is offered too
    expect(component.otherOptions(component.files[0])).toContain('C:/games/nfs2/TRACKS/PC/TR050.QFS');
  });

  it('shows nothing for a resource without linked files', async () => {
    api.linkedFiles.and.returnValue(Promise.resolve([]));
    component.resourceId = 'games/nfs2/TRACKS/PC/TR02.COL';
    component.ngOnChanges({ resourceId: new SimpleChange('x', component.resourceId, false) });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.rows')).toBeNull();
  });

  it('marks where the data of a file comes from and opens it in a tab', async () => {
    const file = component.files[0];
    const id = 'games/nfs2/TRACKS/PC/TR020.QFS';
    expect(component.source(file)).toBe('disk');
    files.add({ id, path: file.path!, resource: null, error: null }, false);
    expect(component.source(file)).toBe('tab');
    files.unsaved$.next(new Set([id]));
    expect(component.source(file)).toBe('unsaved');
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.sourceMark').textContent.trim()).toBe('tab ●');
    expect(component.source(textures({ folder: true }))).toBeNull();
    fixture.nativeElement.querySelector('.openButton').click();
    expect(openFile).toHaveBeenCalledWith('games/nfs2/TRACKS/PC/TR020.QFS', { recent: false });
  });
});
