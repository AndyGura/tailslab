import { Object3D } from 'three';

// Switches between sets of meshes (levels of detail, damage...): a radio group in the outliner
export type ViewFilterOpts = {
  name: string;
  filterGroups: string[];
  checkedIndex: number;
  pickFunction: (object: Object3D) => number;
};

// A control of the model editor's sidebar, for a preview feature of the format (car lights, wheel speed...)
export type EditorControl =
  | {
      label: string;
      type: 'checkbox';
      value: boolean;
      change: (value: boolean) => void;
    }
  | {
      label: string;
      type: 'radio';
      options: string[];
      value: string;
      change: (value: string) => void;
    }
  | {
      // a choice of many options (a car's parts, its vinyls): a drop-down list, the options in `sections` under their
      // titles when given (every option of `options` in one of them)
      label: string;
      type: 'select';
      options: string[];
      sections?: { title: string; options: string[] }[];
      value: string;
      change: (value: string) => void;
    }
  | {
      label: string;
      type: 'color';
      value: number;
      change: (value: number) => void;
    }
  | {
      label: string;
      type: 'slider';
      value: number;
      minValue: number;
      maxValue: number;
      valueStep: number;
      // text shown next to the label
      format?: (value: number) => string;
      // a play button: while it plays, the value grows by this every animation tick (15 per second), from the minimum
      // again after the maximum
      playStep?: number;
      change: (value: number) => void;
    }
  | {
      label: string;
      type: 'button';
      click: () => void;
    };

// A section of the sidebar with controls
export type EditorControlGroup = {
  title: string;
  controls: EditorControl[];
};

// A host drawing a model's meshes by rules of its own, setting their `visible` (a car controller's articles by slot,
// level of detail, view): which meshes it draws, and the meshes the outliner hides, never to be drawn
export type MeshDrawRule = {
  drawn: (mesh: Object3D) => boolean;
  hide: (hidden: ReadonlySet<Object3D>) => void;
};

// Tabs over the sidebar's controls (a car in the showroom or in a race...): the host gives the controls of the tab
// picked in `change`
export type EditorControlTabs = {
  options: string[];
  value: string;
  change: (value: string) => void;
};

/** Handles of a spatial edit kind shown at new positions while they are dragged (export space) */
export type HandlesPreview = { kind: string; moves: { id: string; position: [number, number, number] }[] };
