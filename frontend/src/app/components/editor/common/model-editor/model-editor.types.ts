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

/** Handles of a spatial edit kind shown at new positions while they are dragged (export space) */
export type HandlesPreview = { kind: string; moves: { id: string; position: [number, number, number] }[] };
