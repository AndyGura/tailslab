import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { PolygonPropertiesBase } from './polygon-properties';
import { ChangesService } from '../../../../../services/changes.service';

// A format's polygon properties counting its refreshes
@Component({ selector: 'app-counting-polygon-properties', template: '' })
class CountingPolygonProperties extends PolygonPropertiesBase {
  refreshes = 0;

  protected override refresh(): void {
    this.refreshes++;
  }
}

describe('PolygonPropertiesBase', () => {
  let change$: Subject<string>;
  let component: CountingPolygonProperties;

  beforeEach(() => {
    change$ = new Subject<string>();
    TestBed.configureTestingModule({ providers: [{ provide: ChangesService, useValue: { change$ } }] });
    const fixture = TestBed.createComponent(CountingPolygonProperties);
    fixture.componentRef.setInput('resourceId', 'GEOMETRY.BIN__children/1');
    fixture.detectChanges();
    component = fixture.componentInstance;
    component.refreshes = 0;
  });

  const nextTask = () => new Promise(resolve => setTimeout(resolve));

  it('should refresh once after the changes of a bundle', async () => {
    for (let i = 0; i < 50; i++) {
      change$.next(`GEOMETRY.BIN__children/1/data/polygons/${i}/uv`);
    }
    await nextTask();
    expect(component.refreshes).toBe(1);
  });

  it("should leave a change of another entry of the file alone: the 12th's is no change of the 1st's", async () => {
    change$.next('GEOMETRY.BIN__children/12/data/polygons/0');
    await nextTask();
    expect(component.refreshes).toBe(0);
    change$.next('GEOMETRY.BIN__children/1');
    await nextTask();
    expect(component.refreshes).toBe(1);
  });
});
