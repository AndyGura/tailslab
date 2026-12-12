import { Group, Mesh, MeshBasicMaterial, Object3D } from 'three';
import { ModelVisibility } from './model-visibility';

function meshes(...names: string[]): Object3D[] {
  return names.map(name => Object.assign(new Object3D(), { name }));
}

describe('ModelVisibility', () => {
  it('should keep hidden meshes when the same model is loaded again, and show everything of another one', () => {
    const visibility = new ModelVisibility();
    const first = meshes('body', 'wheel');
    visibility.setMeshes(first, false);
    visibility.toggleMesh(first[1]);
    expect(first.map(m => m.visible)).toEqual([true, false]);
    // the model exported again after an edit: new objects, the same names
    const again = meshes('body', 'wheel');
    visibility.setMeshes(again, true);
    expect(again.map(m => m.visible)).toEqual([true, false]);
    const other = meshes('body', 'wheel');
    visibility.setMeshes(other, false);
    expect(other.map(m => m.visible)).toEqual([true, true]);
  });

  it('should show the meshes the filters pick, and hidden groups stay hidden', () => {
    const visibility = new ModelVisibility();
    visibility.groupFunction = m => m.name.split('_')[0];
    visibility.setFilters([
      {
        name: 'LOD',
        filterGroups: ['high', 'low'],
        checkedIndex: 0,
        pickFunction: m => (m.name.endsWith('_low') ? 1 : 0),
      },
    ]);
    const model = meshes('body_high', 'body_low', 'glass_high', 'glass_low');
    visibility.setMeshes(model, false);
    expect(visibility.displayMeshes.map(m => m.name)).toEqual(['body_high', 'glass_high']);
    visibility.toggleGroup('glass');
    visibility.filters[0].opts.checkedIndex = 1;
    visibility.apply();
    expect(model.map(m => m.visible)).toEqual([false, true, false, false]);
    visibility.showGroupOnly('glass');
    expect(model.map(m => m.visible)).toEqual([false, false, false, true]);
  });

  it('should filter the meshes it was given after the host moves them into groups, a filter of one group no choice', () => {
    const visibility = new ModelVisibility();
    visibility.setFilters([
      {
        name: 'LOD',
        filterGroups: ['High', 'Low', 'Other'],
        checkedIndex: 0,
        pickFunction: m => {
          const index = ['hp_', 'lp_'].findIndex(p => m.name.startsWith(p));
          return index >= 0 ? index : 2;
        },
      },
    ]);
    const root = new Object3D();
    const model = meshes('hp_0', 'lp_1');
    root.add(...model);
    visibility.setMeshes(root.children, false);
    // a car's controller puts the meshes into a group of its own (FCE4 parts)
    const body = new Group();
    body.name = 'body';
    root.add(body);
    body.add(...model);
    expect(visibility.filters[0].hasChoice).toBeTrue();
    expect(visibility.filters[0].isGroupEmpty('Other')).toBeTrue();
    visibility.filters[0].opts.checkedIndex = 1;
    visibility.apply();
    expect(model.map(m => m.visible)).toEqual([false, true]);
    expect(body.visible).toBeTrue();
    visibility.setMeshes(meshes('part_0', 'part_1'), false);
    expect(visibility.filters[0].hasChoice).toBeFalse();
    expect(visibility.displayMeshes.map(m => m.name)).toEqual(['part_0', 'part_1']);
  });

  it('should list what the model draws: not the meshes its controls hide through groups or materials', () => {
    const visibility = new ModelVisibility();
    const root = new Object3D();
    const model = ['body', 'wheel', 'lights'].map(name => Object.assign(new Mesh(), { name }));
    root.add(...model);
    visibility.setMeshes(root.children, false);
    // a car's controller: the wheel in a group of its own, hidden; the lights' material off
    const wheel = new Group();
    root.add(wheel);
    wheel.add(model[1]);
    wheel.visible = false;
    (model[2].material as MeshBasicMaterial).visible = false;
    visibility.refreshListing();
    expect(visibility.listedMeshes.map(m => m.name)).toEqual(['body']);
    // "show / hide all" and "this one only": the listed ones
    visibility.toggleAll();
    expect(model.map(m => m.visible)).toEqual([false, true, true]);
  });

  it('should list the meshes a host rule draws and give it the hidden ones', () => {
    const visibility = new ModelVisibility();
    visibility.groupFunction = m => m.name.split('_')[0];
    const model = meshes('body_LOD1', 'body_LOD2', 'wheel_LOD1');
    visibility.setMeshes(model, false);
    let hidden: Object3D[] = [];
    // a car controller: the first level drawn, `visible` its own
    visibility.rule = { drawn: m => m.name.endsWith('LOD1'), hide: set => (hidden = [...set]) };
    expect(visibility.listedGroups.map(g => g.alias)).toEqual(['body', 'wheel']);
    visibility.toggleGroup('wheel');
    expect(hidden).toEqual([model[2]]);
    expect(visibility.isVisible(model[2])).toBeFalse();
    expect(model[2].visible).toBeTrue();
    // the rule draws other meshes: listed after the controls changed
    visibility.rule = { drawn: m => m.name.startsWith('body'), hide: set => (hidden = [...set]) };
    expect(visibility.listedGroups.map(g => g.alias)).toEqual(['body']);
    expect(hidden).toEqual([model[2]]);
  });
});
