import { Component, NO_ERRORS_SCHEMA } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { FileTabComponent } from './file-tab.component';
import { HiddenLists } from '../editor/common/list-panel/list-panel.component';

@Component({
  template: `
    <app-file-tab [tab]="tabA"></app-file-tab>
    <app-file-tab [tab]="tabB"></app-file-tab>
  `,
  standalone: false,
})
class TwoTabsComponent {
  tabA = { path: '/g/A.VIV' } as any;
  tabB = { path: '/g/B.VIV' } as any;
}

describe('FileTabComponent', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      declarations: [FileTabComponent, TwoTabsComponent],
      schemas: [NO_ERRORS_SCHEMA],
    });
  });

  it("keeps the lists hidden in one tab apart from another tab's", () => {
    const fixture = TestBed.createComponent(TwoTabsComponent);
    fixture.detectChanges();
    const [a, b] = fixture.debugElement
      .queryAll(By.directive(FileTabComponent))
      .map(tab => tab.injector.get(HiddenLists));
    expect(a).not.toBe(b);
    a.hide(0);
    expect(a.depth()).toBe(0);
    expect(b.depth()).toBe(-1);
  });
});
