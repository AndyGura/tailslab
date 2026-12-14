import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ListHideButtonComponent, ListPanelComponent } from './list-panel.component';
import { DetailPaneComponent } from '../detail-pane/detail-pane.component';

// a file's list, the list of its selected entry in the pane next to it
@Component({
  template: `<div style="display: flex; width: 900px; height: 300px">
    <app-list-panel>
      <div class="title">archive <app-list-hide-button></app-list-hide-button></div>
      <div style="width: 150px">the names</div>
    </app-list-panel>
    <app-detail-pane>
      <div style="display: flex; height: 200px">
        <app-list-panel>
          <div class="title">entry <app-list-hide-button></app-list-hide-button></div>
          <div style="width: 100px">the names</div>
        </app-list-panel>
        <app-detail-pane><span class="editor">the entry of the entry</span></app-detail-pane>
      </div>
    </app-detail-pane>
  </div>`,
  imports: [ListPanelComponent, ListHideButtonComponent, DetailPaneComponent],
})
class NestedListsComponent {}

describe('ListPanelComponent', () => {
  let fixture: ComponentFixture<NestedListsComponent>;
  let outer: HTMLElement;
  let inner: HTMLElement;

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [NestedListsComponent] }).compileComponents();
    fixture = TestBed.createComponent(NestedListsComponent);
    fixture.detectChanges();
    [outer, inner] = Array.from(fixture.nativeElement.querySelectorAll('app-list-panel')) as HTMLElement[];
  });

  const click = (element: Element | null) => {
    (element as HTMLElement).click();
    fixture.detectChanges();
  };
  const hidden = () => [outer.classList.contains('collapsed'), inner.classList.contains('collapsed')];
  const restoreTabs = () => fixture.nativeElement.querySelectorAll('.restore-tab') as NodeListOf<HTMLElement>;

  it('fits its content, keeps a dragged width for its depth and fits again on a double click', () => {
    const pointer = (type: string, clientX: number) => new PointerEvent(type, { clientX, bubbles: true });
    expect(outer.getBoundingClientRect().width).toBe(150);
    expect(inner.getBoundingClientRect().width).toBe(100);

    const resizer = inner.querySelector('.resizer') as HTMLElement;
    resizer.dispatchEvent(pointer('pointerdown', 500));
    window.dispatchEvent(pointer('pointermove', 560));
    window.dispatchEvent(pointer('pointerup', 560));
    fixture.detectChanges();
    expect(inner.getBoundingClientRect().width).toBe(160);
    expect(outer.getBoundingClientRect().width).toBe(150);

    resizer.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    fixture.detectChanges();
    expect(inner.getBoundingClientRect().width).toBe(100);
  });

  it('hides itself and the lists outside it, the tab over the editor showing them again', () => {
    click(inner.querySelector('.list-hide-button'));
    expect(hidden()).toEqual([true, true]);
    expect(outer.getBoundingClientRect().width).toBe(0);
    expect(inner.getBoundingClientRect().width).toBe(0);
    expect(restoreTabs().length).toBe(1);
    expect(inner.contains(restoreTabs()[0])).toBeTrue();
    expect(restoreTabs()[0].getBoundingClientRect().width).toBeGreaterThan(0);

    click(restoreTabs()[0]);
    expect(hidden()).toEqual([false, false]);
    expect(restoreTabs().length).toBe(0);
  });

  it('takes back the last hide only', () => {
    click(outer.querySelector('.list-hide-button'));
    expect(hidden()).toEqual([true, false]);
    click(inner.querySelector('.list-hide-button'));
    expect(hidden()).toEqual([true, true]);

    click(restoreTabs()[0]);
    expect(hidden()).toEqual([true, false]);
    expect(outer.contains(restoreTabs()[0])).toBeTrue();
    click(restoreTabs()[0]);
    expect(hidden()).toEqual([false, false]);
  });
});
