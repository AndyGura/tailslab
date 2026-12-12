import { Material, Mesh, Object3D } from 'three';
import { MeshDrawRule, ViewFilterOpts } from './model-editor.types';

export type VisibilityGroup = {
  visible: boolean;
  meshes: Object3D[];
  // sorted animation frame numbers, empty if the group is not animated
  frames: number[];
  frame: number;
  playing: boolean;
};

export class ViewFilter {
  private _meshes: Object3D[] = [];

  constructor(public opts: ViewFilterOpts) {}

  // `keepChoice`: the same model loaded again keeps the group picked, while it has meshes
  setMeshes(meshes: Object3D[], keepChoice: boolean) {
    this._meshes = meshes;
    if (!keepChoice || this.isGroupEmpty(this.opts.filterGroups[this.opts.checkedIndex])) {
      this.selectFirstNonEmptyGroup();
    }
  }

  isGroupEmpty(group: string): boolean {
    const groupIndex = this.opts.filterGroups.indexOf(group);
    return !this._meshes.some(m => this.opts.pickFunction(m) === groupIndex);
  }

  // whether the model gives a choice: meshes in two groups or more (else the one group is shown, without the filter)
  get hasChoice(): boolean {
    return this.opts.filterGroups.filter(g => !this.isGroupEmpty(g)).length > 1;
  }

  listSelectedGroupMeshes(): Object3D[] {
    return this._meshes.filter(m => this.opts.pickFunction(m) === this.opts.checkedIndex);
  }

  private selectFirstNonEmptyGroup(): void {
    const index = this.opts.filterGroups.findIndex(g => !this.isGroupEmpty(g));
    this.opts.checkedIndex = Math.max(index, 0);
  }
}

// Whether three.js draws a mesh whatever its own `visible`: its parents shown, a material of it shown
function drawnByParents(mesh: Object3D): boolean {
  for (let o = mesh.parent; o; o = o.parent) {
    if (!o.visible) {
      return false;
    }
  }
  const material = (mesh as Mesh).material as Material | Material[] | undefined;
  return !material || [material].flat().some(m => m.visible);
}

/**
 * Which meshes of a model are shown (the model editor's outliner): the meshes the view filters pick, each mesh or each
 * group of meshes (`groupFunction`) on or off, groups of animation frames (`frameFunction`) showing one frame at a time.
 * Loading the same model again (after an edit) keeps what was hidden, by mesh name and group. The outliner lists what
 * the model draws (`listedMeshes`, `listedGroups`, `refreshListing` after its controls changed): the filters' meshes
 * but those a host's controls hide, through groups or materials of their own or by the `rule` of a host setting the
 * meshes' `visible` itself (a car's articles), which then hides the meshes hidden here too
 */
export class ModelVisibility {
  meshes: Object3D[] = [];
  // the meshes the filters pick
  displayMeshes: Object3D[] = [];
  groups: { [alias: string]: VisibilityGroup } | null = null;
  // what the outliner lists: the meshes or groups (sorted by alias) of the filters' meshes the model draws
  listedMeshes: Object3D[] = [];
  listedGroups: { alias: string; group: VisibilityGroup }[] = [];
  filters: ViewFilter[] = [];
  groupFunction: ((object: Object3D) => string) | null = null;
  frameFunction: ((object: Object3D) => number | null) | null = null;
  private _rule: MeshDrawRule | null = null;
  // hidden meshes (by name) and groups (by alias), animation states of groups: kept when the model is loaded again
  private readonly hiddenMeshes = new Set<string>();
  private readonly hiddenGroups = new Set<string>();
  private animationStates: { [alias: string]: { frame: number; playing: boolean } } = {};
  // with a rule: the meshes hidden here, given to it
  private readonly ruleHidden = new Set<Object3D>();

  get rule(): MeshDrawRule | null {
    return this._rule;
  }

  // A host drawing the meshes by rules of its own (null: none): it gets the meshes hidden here
  set rule(value: MeshDrawRule | null) {
    this._rule = value;
    this.apply();
  }

  // Whether the mesh is on here (shown when the model draws it)
  isVisible(mesh: Object3D): boolean {
    return this._rule ? !this.ruleHidden.has(mesh) : mesh.visible;
  }

  // The outliner's lists again: the model's controls may draw other meshes
  refreshListing() {
    const drawn = (mesh: Object3D) => drawnByParents(mesh) && (!this._rule || this._rule.drawn(mesh));
    this.listedMeshes = this.displayMeshes.filter(drawn);
    this.listedGroups = Object.entries(this.groups ?? {})
      .filter(([, group]) => group.meshes.some(drawn))
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([alias, group]) => ({ alias, group }));
  }

  get isPlaying(): boolean {
    return !!this.groups && Object.values(this.groups).some(g => g.playing);
  }

  // A model loaded: `sameModel` keeps the hidden meshes and groups and the filters' choices. The meshes as they are
  // now (a copy of the list): a host may move them into groups of its own afterwards (a car's parts), their own
  // `visible` stays this one's
  setMeshes(meshes: Object3D[], sameModel: boolean) {
    if (!sameModel) {
      this.hiddenMeshes.clear();
      this.hiddenGroups.clear();
      this.animationStates = {};
    }
    this.ruleHidden.clear();
    meshes = [...meshes];
    this.meshes = meshes;
    for (const f of this.filters) {
      f.setMeshes(meshes, sameModel);
    }
    this.apply();
  }

  // Meshes added to the model loaded (a car's shared parts), the filters' choices kept
  addMeshes(meshes: Object3D[]) {
    this.meshes = [...this.meshes, ...meshes];
    for (const f of this.filters) {
      f.setMeshes(this.meshes, true);
    }
    this.apply();
  }

  setFilters(opts: ViewFilterOpts[]) {
    this.filters = opts.map(o => new ViewFilter(o));
    for (const f of this.filters) {
      f.setMeshes(this.meshes, false);
    }
    this.apply();
  }

  // The filters' meshes shown (but the hidden ones), the groups made of them
  apply() {
    let display = this.meshes;
    for (const f of this.filters) {
      const picked = new Set(f.listSelectedGroupMeshes());
      display = display.filter(m => picked.has(m));
    }
    this.displayMeshes = display;
    for (const m of this.meshes) {
      this.show(m, false);
    }
    for (const m of display) {
      this.show(m, !this.hiddenMeshes.has(m.name));
    }
    this.rebuildGroups();
    this.commit();
    this.refreshListing();
  }

  toggleMesh(mesh: Object3D) {
    this.setMeshVisible(mesh, !this.isVisible(mesh));
    this.commit();
  }

  // Only this mesh shown (of the listed ones)
  showMeshOnly(mesh: Object3D) {
    for (const m of this.listedMeshes) {
      this.setMeshVisible(m, m === mesh);
    }
    this.commit();
  }

  toggleGroup(alias: string) {
    if (!this.groups) return;
    this.setGroupVisible(alias, !this.groups[alias].visible);
    this.commit();
  }

  showGroupOnly(alias: string) {
    if (!this.groups) return;
    for (const { alias: al } of this.listedGroups) {
      this.setGroupVisible(al, al === alias);
    }
    this.commit();
  }

  // The listed meshes or groups all shown, or all hidden when they are all shown
  toggleAll() {
    if (this.groups) {
      const visible = !this.listedGroups.every(({ group }) => group.visible);
      for (const { alias } of this.listedGroups) {
        this.setGroupVisible(alias, visible);
      }
    } else {
      const visible = !this.listedMeshes.every(m => this.isVisible(m));
      for (const mesh of this.listedMeshes) {
        this.setMeshVisible(mesh, visible);
      }
    }
    this.commit();
  }

  toggleGroupAnimation(alias: string) {
    if (!this.groups) return;
    const group = this.groups[alias];
    group.playing = !group.playing;
    if (!group.playing) {
      // stop on the first frame
      group.frame = group.frames[0];
      this.applyGroup(group);
      this.commit();
    }
    this.animationStates[alias] = { frame: group.frame, playing: group.playing };
  }

  // The next frame of the playing groups
  tick() {
    if (!this.groups) return;
    for (const alias in this.groups) {
      const group = this.groups[alias];
      if (!group.playing) continue;
      group.frame = group.frames[(group.frames.indexOf(group.frame) + 1) % group.frames.length];
      this.animationStates[alias].frame = group.frame;
      this.applyGroup(group);
    }
    this.commit();
  }

  // A mesh on or off here: its `visible`, or with a rule the meshes given to it
  private show(mesh: Object3D, visible: boolean) {
    if (!this._rule) {
      mesh.visible = visible;
    } else if (visible) {
      this.ruleHidden.delete(mesh);
    } else {
      this.ruleHidden.add(mesh);
    }
  }

  private commit() {
    this._rule?.hide(this.ruleHidden);
  }

  private setMeshVisible(mesh: Object3D, visible: boolean) {
    this.show(mesh, visible);
    if (visible) {
      this.hiddenMeshes.delete(mesh.name);
    } else {
      this.hiddenMeshes.add(mesh.name);
    }
  }

  private setGroupVisible(alias: string, visible: boolean) {
    this.groups![alias].visible = visible;
    if (visible) {
      this.hiddenGroups.delete(alias);
    } else {
      this.hiddenGroups.add(alias);
    }
    this.applyGroup(this.groups![alias]);
  }

  private applyGroup(group: VisibilityGroup) {
    for (const mesh of group.meshes) {
      this.show(
        mesh,
        group.visible && (group.frames.length < 2 || !this.frameFunction || this.frameFunction(mesh) === group.frame),
      );
    }
  }

  private rebuildGroups() {
    if (!this.groupFunction) {
      this.groups = null;
      return;
    }
    this.groups = {};
    for (const mesh of this.displayMeshes) {
      const alias = this.groupFunction(mesh);
      const group = (this.groups[alias] ??= {
        visible: !this.hiddenGroups.has(alias),
        meshes: [],
        frames: [],
        frame: 0,
        playing: false,
      });
      group.meshes.push(mesh);
    }
    for (const alias in this.groups) {
      const group = this.groups[alias];
      if (this.frameFunction) {
        const frames = new Set<number>();
        for (const mesh of group.meshes) {
          const frame = this.frameFunction(mesh);
          if (frame !== null) {
            frames.add(frame);
          }
        }
        group.frames = Array.from(frames).sort((a, b) => a - b);
      }
      if (group.frames.length > 1) {
        const state = this.animationStates[alias];
        group.playing = !!state?.playing;
        group.frame = state && group.frames.includes(state.frame) ? state.frame : group.frames[0];
      }
      this.applyGroup(group);
    }
  }
}
