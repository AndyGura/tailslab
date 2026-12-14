// An unloaded lazy part (archive entry, bundle chunk) rendered by the backend: a dict with the values known without
// parsing it (alias, chunk id) and this marker. `MainService.ensureLoaded` replaces its content in place with the
// parsed data
export const LAZY_MARKER = '__lazy__';
// with the marker, the part's name known without parsing it (a Black Box chunk's, from its header): `lazyLabel`
export const LAZY_LABEL = '__label__';

export const isLazyStub = (data: any): boolean =>
  !!data && typeof data === 'object' && !Array.isArray(data) && data[LAZY_MARKER] === true;

// the labels of the stubs loaded since, by the filled object
const loadedLabels = new WeakMap<object, string>();

// The name of a lazy part (`LAZY_LABEL`), unloaded or loaded since; null for none
export function lazyLabel(data: any): string | null {
  if (!data || typeof data !== 'object') return null;
  const label = data[LAZY_LABEL] ?? loadedLabels.get(data);
  return typeof label === 'string' ? label : null;
}

// Keeps the label of a stub about to be filled with its parsed data (`MainService.ensureLoaded`)
export function keepLazyLabel(stub: any) {
  const label = lazyLabel(stub);
  if (label !== null) loadedLabels.set(stub, label);
}
