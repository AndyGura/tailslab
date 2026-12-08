import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Editor3dShellComponent } from './editor-3d-shell.component';
import { DetailPaneComponent } from '../../detail-pane/detail-pane.component';
import { ListPanelComponent } from '../../list-panel/list-panel.component';

// a file's list, the list of its selected entry, the 3D editor of that entry's selected entry
@Component({
  template: `<div style="display: flex; width: 900px; height: 400px">
    <app-list-panel>file</app-list-panel>
    <app-detail-pane>
      <div style="display: flex; height: 300px">
        <app-list-panel>entry</app-list-panel>
        <app-detail-pane><app-editor-3d-shell></app-editor-3d-shell></app-detail-pane>
      </div>
    </app-detail-pane>
  </div>`,
  imports: [ListPanelComponent, DetailPaneComponent, Editor3dShellComponent],
})
class ShellInListsComponent {}

describe('Editor3dShellComponent', () => {
  const maximizeButton = (fixture: ComponentFixture<unknown>): HTMLButtonElement | undefined =>
    Array.from(
      fixture.nativeElement.querySelectorAll('app-editor-3d-shell .header > button') as NodeListOf<HTMLButtonElement>,
    ).find(b => b.textContent?.includes('open_in_full') || b.textContent?.includes('close_fullscreen'));

  it('maximizes by hiding the lists it is in, and shows them again', async () => {
    await TestBed.configureTestingModule({ imports: [ShellInListsComponent] }).compileComponents();
    const fixture = TestBed.createComponent(ShellInListsComponent);
    fixture.detectChanges();
    const lists = Array.from(fixture.nativeElement.querySelectorAll('app-list-panel')) as HTMLElement[];
    const hidden = () => lists.map(list => list.classList.contains('collapsed'));

    maximizeButton(fixture)!.click();
    fixture.detectChanges();
    expect(hidden()).toEqual([true, true]);
    expect(maximizeButton(fixture)!.textContent).toContain('close_fullscreen');

    maximizeButton(fixture)!.click();
    fixture.detectChanges();
    expect(hidden()).toEqual([false, false]);
  });

  it('offers no maximize for the editor of a whole file, in no list editor', async () => {
    await TestBed.configureTestingModule({ imports: [Editor3dShellComponent] }).compileComponents();
    const fixture = TestBed.createComponent(Editor3dShellComponent);
    fixture.detectChanges();
    expect(maximizeButton(fixture)).toBeUndefined();
  });
});
