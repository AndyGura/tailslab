import { EditorControlGroup } from './model-editor.types';
import { PreviewControlValues } from './preview-control-values';

// the controls a host builds for each load of its model, with their defaults
const build = (changes: string[]): EditorControlGroup[] => [
  {
    title: 'NFS5 front-end model',
    controls: [
      {
        label: 'LOD',
        type: 'slider',
        value: 0,
        minValue: 0,
        maxValue: 6,
        valueStep: 1,
        change: v => changes.push(`LOD ${v}`),
      },
      {
        label: 'Detail',
        type: 'radio',
        options: ['Low', 'High'],
        value: 'High',
        change: v => changes.push(`Detail ${v}`),
      },
      { label: 'Reset', type: 'button', click: () => changes.push('Reset') },
      {
        label: 'Spoiler',
        type: 'select',
        options: ['None', 'FLYTE', 'DRAG'],
        value: 'None',
        change: v => changes.push(`Spoiler ${v}`),
      },
    ],
  },
];

describe('PreviewControlValues', () => {
  it('gives the controls built again the values set before', () => {
    const values = new PreviewControlValues();
    const changes: string[] = [];
    const first = build(changes);
    values.set(first, first[0].controls[0], 1);
    values.set(first, first[0].controls[1], 'Low');
    values.set(first, first[0].controls[3], 'DRAG');
    const again = build(changes);
    expect(values.restore(again)).toBeTrue();
    expect(changes).toEqual(['LOD 1', 'Detail Low', 'Spoiler DRAG']);
    expect(again[0].controls.map(c => (c as any).value)).toEqual([1, 'Low', undefined, 'DRAG']);
    // the values the controls have already: nothing to change
    expect(values.restore(again)).toBeFalse();
  });

  it('keeps a slider value out of the range of the slider built again', () => {
    const values = new PreviewControlValues();
    const changes: string[] = [];
    const first = build(changes);
    values.set(first, first[0].controls[0], 1);
    // a car's detail switched to Low: the LOD slider starts at 3
    const again = build(changes);
    (again[0].controls[0] as any).minValue = 3;
    (again[0].controls[0] as any).value = 3;
    expect(values.restore(again)).toBeFalse();
    expect(changes).toEqual([]);
  });

  it('keeps nothing for another model, nor a value which is no option', () => {
    const values = new PreviewControlValues();
    const changes: string[] = [];
    const first = build(changes);
    values.set(first, first[0].controls[1], 'Medium');
    values.set(first, first[0].controls[3], 'GRIFTER');
    expect(values.restore(build(changes))).toBeFalse();
    values.set(first, first[0].controls[0], 3);
    values.clear();
    expect(values.restore(build(changes))).toBeFalse();
    expect(changes).toEqual([]);
  });

  it('forgets the values a button of their group changed', () => {
    const values = new PreviewControlValues();
    const changes: string[] = [];
    const first = build(changes);
    values.set(first, first[0].controls[0], 4);
    values.set(first, first[0].controls[1], 'Low');
    // the host's controls built again after the button: the level its state, the detail kept
    const again = build(changes);
    (again[0].controls[1] as { value: string }).value = 'Low';
    values.forgetChanged(again, 'NFS5 front-end model');
    expect(values.restore(again)).toBeFalse();
    expect(values.restore(build(changes))).toBeTrue();
    expect(changes).toEqual(['Detail Low']);
  });
});
