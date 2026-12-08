import { Object3D } from 'three';
import { ViewFilterOpts } from './model-editor.types';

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

/**
 * Which meshes of a model are shown (the model editor's outliner): the meshes the view filters pick, each mesh or each
 * group of meshes (`groupFunction`) on or off, groups of animation frames (`frameFunction`) showing one frame at a time.
 * Loading the same model again (after an edit) keeps what was hidden, by mesh name and group
 */
export class ModelVisibility {
  meshes: Object3D[] = [];
  // the meshes the filters pick
  displayMeshes: Object3D[] = [];
  groups: { [alias: string]: VisibilityGroup } | null = null;
  filters: ViewFilter[] = [];
  groupFunction: ((object: Object3D) => string) | null = null;
  frameFunction: ((object: Object3D) => number | null) | null = null;
  // hidden meshes (by name) and groups (by alias), animation states of groups: kept when the model is loaded again
  private readonly hiddenMeshes = new Set<string>();
  private readonly hiddenGroups = new Set<string>();
  private animationStates: { [alias: string]: { frame: number; playing: boolean } } = {};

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
    meshes = [...meshes];
    this.meshes = meshes;
    for (const f of this.filters) {
      f.setMeshes(meshes, sameModel);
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
      m.visible = false;
    }
    for (const m of display) {
      m.visible = !this.hiddenMeshes.has(m.name);
    }
    this.rebuildGroups();
  }

  toggleMesh(mesh: Object3D) {
    this.setMeshVisible(mesh, !mesh.visible);
  }

  // Only this mesh shown
  showMeshOnly(mesh: Object3D) {
    for (const m of this.displayMeshes) {
      this.setMeshVisible(m, m === mesh);
    }
  }

  toggleGroup(alias: string) {
    if (!this.groups) return;
    this.setGroupVisible(alias, !this.groups[alias].visible);
  }

  showGroupOnly(alias: string) {
    if (!this.groups) return;
    for (const al in this.groups) {
      this.setGroupVisible(al, al === alias);
    }
  }

  toggleAll() {
    if (this.groups) {
      const visible = !Object.values(this.groups).every(g => g.visible);
      for (const alias in this.groups) {
        this.setGroupVisible(alias, visible);
      }
    } else {
      const visible = !this.displayMeshes.every(m => m.visible);
      for (const mesh of this.displayMeshes) {
        this.setMeshVisible(mesh, visible);
      }
    }
  }

  toggleGroupAnimation(alias: string) {
    if (!this.groups) return;
    const group = this.groups[alias];
    group.playing = !group.playing;
    if (!group.playing) {
      // stop on the first frame
      group.frame = group.frames[0];
      this.applyGroup(group);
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
  }

  private setMeshVisible(mesh: Object3D, visible: boolean) {
    mesh.visible = visible;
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
      mesh.visible =
        group.visible && (group.frames.length < 2 || !this.frameFunction || this.frameFunction(mesh) === group.frame);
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
