import { ComponentFixture, TestBed } from '@angular/core/testing';
import { EntryListComponent, EntryListItem } from './entry-list.component';

describe('EntryListComponent', () => {
  let fixture: ComponentFixture<EntryListComponent>;
  let component: EntryListComponent;
  let selected: unknown[];

  const ITEMS: EntryListItem[] = [
    { key: 'group:A', label: 'A', header: true },
    ...Array.from({ length: 1000 }, (_, i) => ({ key: i, label: `item ${i}` })),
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
    expect(selected.slice(1, 4)).toEqual([4, 999, 0]);
    expect(selected[4]).toBeGreaterThan(5);
    fixture.componentRef.setInput('selectedKey', 0);
    key('Home');
    key('ArrowUp');
    expect(selected.length).toBe(5);
  });
});
