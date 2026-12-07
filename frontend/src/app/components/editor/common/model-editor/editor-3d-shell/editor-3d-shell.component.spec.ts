import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Editor3dShellComponent } from './editor-3d-shell.component';

describe('Editor3dShellComponent', () => {
  let fixture: ComponentFixture<Editor3dShellComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [Editor3dShellComponent] }).compileComponents();
    fixture = TestBed.createComponent(Editor3dShellComponent);
  });

  const maximizeButton = (): HTMLButtonElement | undefined =>
    Array.from(fixture.nativeElement.querySelectorAll('.header > button') as NodeListOf<HTMLButtonElement>).find(
      b => b.textContent?.includes('open_in_full') || b.textContent?.includes('close_fullscreen'),
    );

  it('covers the window when maximized', () => {
    fixture.detectChanges();
    maximizeButton()!.click();
    fixture.detectChanges();
    expect(fixture.nativeElement.classList).toContain('maximized');
  });

  it('offers no maximize for the editor of a whole file', () => {
    fixture.componentRef.setInput('maximizable', false);
    fixture.componentInstance.maximized = true;
    fixture.detectChanges();
    expect(maximizeButton()).toBeUndefined();
    expect(fixture.nativeElement.classList).not.toContain('maximized');
  });
});
