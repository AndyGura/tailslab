import { TestBed } from '@angular/core/testing';
import { Object3D } from 'three';
import { NfsuBinGeometryBlockUiComponent } from './nfsu-bin-geometry.block-ui.component';
import { modelComponentFixture } from '../../common/model-editor/model-editor.component.spec';

describe('NfsuBinGeometryBlockUiComponent', () => {
  it('should keep the view filters (the level of detail and parts picked) when its model is loaded again', async () => {
    const fixture = modelComponentFixture(NfsuBinGeometryBlockUiComponent);
    const component = fixture.componentInstance;
    // an NFSU2 / NFSMW car: exported without car.json
    component.preview.files = [];
    const filters = component.previewViewFilters;
    await component.onObjectLoaded(new Object3D());
    await component.onObjectLoaded(new Object3D());
    // the editor's input set again would pick the first level and parts again
    expect(component.previewViewFilters).toBe(filters);
    fixture.destroy();
  });

  it("should not share the filters' choices with the editor of another car", () => {
    const a = modelComponentFixture(NfsuBinGeometryBlockUiComponent);
    const b = TestBed.createComponent(NfsuBinGeometryBlockUiComponent);
    const filtersA = a.componentInstance.previewViewFilters;
    const filtersB = b.componentInstance.previewViewFilters;
    expect(filtersA.length).toBe(2);
    filtersA.forEach((filter, i) => expect(filter).not.toBe(filtersB[i]));
    a.destroy();
    b.destroy();
  });
});
