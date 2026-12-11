import { Subject } from 'rxjs';
import { fieldDescription, kmhText, resourceChanges, roundedTo, typedNumber, valueAt } from './track-area-values';

describe('track area values', () => {
  const input = (value: string) => ({ value }) as HTMLInputElement;

  it('shows numbers rounded and speeds in km/h', () => {
    expect(roundedTo(1.23456, 2)).toBe(1.23);
    expect(roundedTo(undefined as any, 2)).toBe(0);
    expect(kmhText(10)).toBe('36 km/h');
  });

  it('takes a typed number, rounded for an integer field, none when it is no number', () => {
    expect(typedNumber(input('2.6'))).toBe(2.6);
    expect(typedNumber(input('2.6'), true)).toBe(3);
    expect(typedNumber(input('abc'))).toBeNull();
    expect(typedNumber(input(''), true)).toBeNull();
  });

  it('reads a value by its path and a field description by its name', () => {
    expect(valueAt({ a: [{ b: 4 }] }, 'a/0/b')).toBe(4);
    expect(valueAt({ a: [] }, 'a/0/b')).toBeUndefined();
    expect(fieldDescription([{ name: 'x', description: 'The x' }], 'x')).toBe('The x');
    expect(fieldDescription(undefined, 'x')).toBe('');
  });

  it("passes the changes of the resource's data only", () => {
    const change$ = new Subject<string>();
    let resourceId: string | undefined = 'g/A.TRI';
    const seen: string[] = [];
    resourceChanges({ change$ } as any, () => resourceId).subscribe(id => seen.push(id));
    change$.next('g/A.TRI__road_spline/3');
    change$.next('g/B.TRI__road_spline/3');
    resourceId = undefined;
    change$.next('g/A.TRI__road_spline/4');
    expect(seen).toEqual(['g/A.TRI__road_spline/3']);
  });
});
