import { NO_ERRORS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MeshNormalsPanelComponent } from './mesh-normals-panel.component';
import { MainService } from '../../../../../services/main.service';
import { SpatialHandle } from '../../spatial-edit/spatial-edit.types';

const vertex = (id: string, normal: [number, number, number]): SpatialHandle =>
  ({ id, chunk: 0, position: [0, 0, 0], rotation: null, label: '', normal }) as SpatialHandle;

describe('MeshNormalsPanelComponent', () => {
  let fixture: ComponentFixture<MeshNormalsPanelComponent>;
  let component: MeshNormalsPanelComponent;
  let api: { meshNormals: jasmine.Spy; meshAutoNormals: jasmine.Spy };

  beforeEach(async () => {
    api = {
      meshNormals: jasmine.createSpy('meshNormals').and.returnValue(Promise.resolve({ changed: true })),
      meshAutoNormals: jasmine.createSpy('meshAutoNormals').and.returnValue(Promise.resolve({ changed: true })),
    };
    await TestBed.configureTestingModule({
      imports: [MeshNormalsPanelComponent],
      providers: [{ provide: MainService, useValue: { api } }],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
    fixture = TestBed.createComponent(MeshNormalsPanelComponent);
    component = fixture.componentInstance;
    fixture.componentRef.setInput('resourceId', 'CONE.FCE');
  });

  const select = (...handles: SpatialHandle[]) => {
    fixture.componentRef.setInput('selection', handles);
    fixture.detectChanges();
  };

  it('shows the components the selected vertices share', () => {
    select(vertex('1', [0, 0, 1]), vertex('2', [0.70710678, 0, 0.70710678]));
    expect(component.normal).toEqual([null, 0, null]);
  });

  it('sets a component of every selected normal, the backend scales them to length 1', async () => {
    select(vertex('1', [0, 0, 1]), vertex('2', [0, 1, 0]));
    await component.setComponent(0, 1);
    expect(api.meshNormals).toHaveBeenCalledWith('CONE.FCE', [
      { id: '1', normal: [1, 0, 1] },
      { id: '2', normal: [1, 1, 0] },
    ]);
  });

  it('sets the component in each normal of a vertex with split normals', async () => {
    const split = {
      ...vertex('3', [0, 0, 1]),
      normals: [
        [0, 0, 1],
        [0, 0, -1],
      ],
    } as SpatialHandle;
    select(split, vertex('4', [0, 0, 1]));
    expect(component.normal).toEqual([0, 0, null]);
    await component.setComponent(1, 1);
    expect(api.meshNormals).toHaveBeenCalledWith('CONE.FCE', [
      {
        id: '3',
        normals: [
          [0, 1, 1],
          [0, 1, -1],
        ],
      },
      { id: '4', normal: [0, 1, 1] },
    ]);
  });

  it('leaves the normals as they are for the value shown (an input left after a change)', async () => {
    select(vertex('1', [0.70710678, 0, 0.70710678]));
    await component.setComponent(0, 0.7071);
    expect(api.meshNormals).not.toHaveBeenCalled();
  });

  it('recalculates the normals of the selection, of all without one', async () => {
    select(vertex('1', [0, 0, 1]), vertex('5', [0, 0, 1]));
    await component.autoNormals();
    expect(api.meshAutoNormals).toHaveBeenCalledWith('CONE.FCE', ['1', '5']);
    select();
    await component.autoNormals();
    expect(api.meshAutoNormals).toHaveBeenCalledWith('CONE.FCE', null);
  });
});
