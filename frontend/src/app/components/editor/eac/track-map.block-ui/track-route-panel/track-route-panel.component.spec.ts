import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TrackRoutePanelComponent } from './track-route-panel.component';
import { MainService } from '../../../../../services/main.service';

describe('TrackRoutePanelComponent', () => {
  it("should say why it can't save as another race when the races can't be listed", async () => {
    const snackBar = jasmine.createSpyObj<MatSnackBar>('MatSnackBar', ['open']);
    const dialog = jasmine.createSpyObj<MatDialog>('MatDialog', ['open']);
    await TestBed.configureTestingModule({
      imports: [TrackRoutePanelComponent],
      providers: [
        {
          provide: MainService,
          useValue: {
            api: { trackSlots: () => Promise.reject({ errorText: 'GLOBALB.BUN not found' }) },
            changes: { settled: () => Promise.resolve() },
          },
        },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: MatDialog, useValue: dialog },
      ],
    }).compileComponents();
    const component = TestBed.createComponent(TrackRoutePanelComponent).componentInstance;
    component.resourceId = 'g/TRACKS/TRACKB1001.lzc';

    await expectAsync(component.saveAsRace()).toBeResolved();
    expect(dialog.open).not.toHaveBeenCalled();
    expect(snackBar.open).toHaveBeenCalledOnceWith(
      jasmine.stringContaining('GLOBALB.BUN not found'),
      'OK',
      jasmine.anything(),
    );
  });

  it('lists the races only once the edits made just before reached the backend', async () => {
    let settle!: () => void;
    const trackSlots = jasmine.createSpy('trackSlots').and.returnValue(Promise.reject({ errorText: 'stop here' }));
    await TestBed.configureTestingModule({
      imports: [TrackRoutePanelComponent],
      providers: [
        {
          provide: MainService,
          useValue: {
            api: { trackSlots },
            changes: { settled: () => new Promise<void>(resolve => (settle = resolve)) },
          },
        },
        { provide: MatSnackBar, useValue: jasmine.createSpyObj<MatSnackBar>('MatSnackBar', ['open']) },
        { provide: MatDialog, useValue: jasmine.createSpyObj<MatDialog>('MatDialog', ['open']) },
      ],
    }).compileComponents();
    const component = TestBed.createComponent(TrackRoutePanelComponent).componentInstance;
    component.resourceId = 'g/TRACKS/TRACKB1001.lzc';
    const saved = component.saveAsRace();
    await Promise.resolve();
    expect(trackSlots).not.toHaveBeenCalled();
    settle();
    await saved;
    expect(trackSlots).toHaveBeenCalledOnceWith('g/TRACKS/TRACKB1001.lzc');
  });
});
