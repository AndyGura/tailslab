import { EditorControl, EditorControlGroup } from './model-editor.types';

/**
 * The values set in a model editor's preview controls (by group title and label): a host builds its controls again for
 * each load of the model (the export after an edit), `restore` gives them the values set before
 */
export class PreviewControlValues {
  private readonly values = new Map<string, any>();

  clear() {
    this.values.clear();
  }

  // `control` of `groups` set to `value`
  set(groups: EditorControlGroup[], control: object, value: any) {
    const group = groups.find(g => g.controls.includes(control as EditorControl));
    if (group) {
      this.values.set(this.key(group, control as EditorControl), value);
    }
  }

  // The values set in the controls of the group `title` forgotten where the host's controls built again show others:
  // a button of the group changed them (a car's repair)
  forgetChanged(groups: EditorControlGroup[], title: string) {
    const group = groups.find(g => g.title === title);
    for (const control of group?.controls ?? []) {
      const key = this.key(group!, control);
      if (control.type !== 'button' && this.values.has(key) && this.values.get(key) !== control.value) {
        this.values.delete(key);
      }
    }
  }

  // The values set before given to the controls (their `change` called; a radio's or a select's value only while it is
  // an option, a slider's only while it is in its range: another control may have narrowed it), whether any changed
  restore(groups: EditorControlGroup[]): boolean {
    let changed = false;
    for (const group of groups) {
      for (const control of group.controls) {
        const key = this.key(group, control);
        if (control.type === 'button' || !this.values.has(key)) {
          continue;
        }
        const value = this.values.get(key);
        const valid =
          control.type === 'radio' || control.type === 'select'
            ? control.options.includes(value)
            : control.type !== 'slider' || (value >= control.minValue && value <= control.maxValue);
        if (value !== control.value && valid) {
          control.value = value;
          (control.change as (value: any) => void)(value);
          changed = true;
        }
      }
    }
    return changed;
  }

  private key(group: EditorControlGroup, control: EditorControl): string {
    return `${group.title}\n${control.label}`;
  }
}
