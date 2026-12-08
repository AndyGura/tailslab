import { Group, Object3D } from 'three';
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
});
