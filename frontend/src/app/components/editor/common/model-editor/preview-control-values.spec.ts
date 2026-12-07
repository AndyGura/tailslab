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
    const again = build(changes);
    expect(values.restore(again)).toBeTrue();
    expect(changes).toEqual(['LOD 1', 'Detail Low']);
    expect(again[0].controls.map(c => (c as any).value)).toEqual([1, 'Low', undefined]);
    // the values the controls have already: nothing to change
    expect(values.restore(again)).toBeFalse();
  });

  it('keeps nothing for another model, nor a value which is no option', () => {
    const values = new PreviewControlValues();
    const changes: string[] = [];
    const first = build(changes);
    values.set(first, first[0].controls[1], 'Medium');
    expect(values.restore(build(changes))).toBeFalse();
    values.set(first, first[0].controls[0], 3);
    values.clear();
    expect(values.restore(build(changes))).toBeFalse();
    expect(changes).toEqual([]);
  });
});
