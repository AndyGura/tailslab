import { filter, Observable } from 'rxjs';
import { ChangesService } from '../../../../services/changes.service';
import { isIdWithin } from '../../../../utils/join-id';

// What the track viewers' area components (TNFS, NFS2-NFS5) share: the values they show and how a value typed in is
// written

const MPS_TO_KMH = 3.6;

// shown with `decimals` decimals at most (the input keeps them as typed until the next change)
export function roundedTo(value: number, decimals: number): number {
  return Math.round((value ?? 0) * 10 ** decimals) / 10 ** decimals;
}

// a speed of m/s in km/h
export function kmhText(mps: number): string {
  return `${Math.round((mps ?? 0) * MPS_TO_KMH)} km/h`;
}

// The number typed into an input (`integer`: rounded), null when it is none: the stored one is shown again
export function typedNumber(input: HTMLInputElement, integer = false): number | null {
  const value = integer ? Math.round(parseFloat(input.value)) : parseFloat(input.value);
  return Number.isFinite(value) ? value : null;
}

// The value at `path` (keys joined by '/') of `data`
export function valueAt(data: any, path: string): any {
  return path.split('/').reduce((d: any, key) => d?.[key], data);
}

// The description of the field `name` of a schema's `fields`, the tooltip of its row
export function fieldDescription(fields: any[] | undefined, name: string): string {
  return fields?.find((f: any) => f.name === name)?.description || '';
}

// A value of a resource set (`id`: its path in the file), one undoable change
export function setValueChange(changes: ChangesService, id: string, oldValue: any, newValue: any): Promise<void> {
  return changes.appendChanges({ op: 'set', id, timestamp: Date.now(), oldValue, newValue });
}

// The changes of the data of the resource `resourceId()` gives: undo / redo, an edit in the viewport or the "Data" tab
export function resourceChanges(changes: ChangesService, resourceId: () => string | undefined): Observable<string> {
  return changes.change$.pipe(filter(id => !!resourceId() && isIdWithin(id, resourceId()!)));
}
