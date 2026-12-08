import { ComponentFixture, TestBed } from '@angular/core/testing';
import { EntryListComponent, EntryListItem, longestItems } from './entry-list.component';

describe('EntryListComponent', () => {
  let fixture: ComponentFixture<EntryListComponent>;
  let component: EntryListComponent;
  let selected: unknown[];

  const ITEMS: EntryListItem[] = [
    { key: 'group:A', label: 'A', header: true },
    ...Array.from({ length: 1000 }, (_, i) => ({ key: i, label: `item ${i}` })),
    { key: 'long', label: 'a name much longer than the others' },
  ];

  const key = (name: string) => component.onKey(new KeyboardEvent('keydown', { key: name }));

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [EntryListComponent] }).compileComponents();
    fixture = TestBed.createComponent(EntryListComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('items', ITEMS);
    fixture.componentRef.setInput('itemSize', 20);
    fixture.componentRef.setInput('maxHeight', '200px');
    selected = [];
    component.select.subscribe(k => selected.push(k));
    fixture.detectChanges();
    // the viewport measures itself and renders its range after the first check
    await new Promise(resolve => setTimeout(resolve, 50));
    fixture.detectChanges();
  });

  it('puts the rows in view only in the page', () => {
    const rows = fixture.nativeElement.querySelectorAll('.row, .group-header').length;
    expect(rows).toBeGreaterThan(5);
    expect(rows).toBeLessThan(100);
  });

  it('moves the selection over the selectable rows with the keys', () => {
    key('ArrowDown');
    expect(selected).toEqual([0]);
    fixture.componentRef.setInput('selectedKey', 5);
    key('ArrowUp');
    key('End');
    key('Home');
    key('PageDown');
    expect(selected.slice(1, 4)).toEqual([4, 'long', 0]);
    expect(selected[4]).toBeGreaterThan(5);
    fixture.componentRef.setInput('selectedKey', 0);
    key('Home');
    key('ArrowUp');
    expect(selected.length).toBe(5);
  });

  it('is as wide as its longest name, without laying out every row', () => {
    const width = component.contentWidth!;
    const label = fixture.nativeElement.querySelector('.measure .label') as HTMLElement;
    expect(label.textContent).toBe('a name much longer than the others');
    expect(width).toBeGreaterThan(label.getBoundingClientRect().width);
    expect(fixture.nativeElement.querySelector('.content-width').style.width).toBe(`${width}px`);
    expect(fixture.nativeElement.querySelectorAll('.measure .row').length).toBe(30);
  });

  it('picks the rows with the longest texts to measure', () => {
    const items: EntryListItem[] = [
      { key: 1, label: 'short' },
      { key: 2, label: 'a long label' },
      { key: 3, label: 'mid', detail: 'with a long detail' },
    ];
    expect(longestItems(items, 2).map(x => x.key)).toEqual([3, 2]);
    expect(longestItems(items, 5)).toBe(items);
  });
});
