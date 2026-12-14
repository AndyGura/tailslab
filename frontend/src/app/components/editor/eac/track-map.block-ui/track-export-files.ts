import type { TrackLayout } from './track-map-adapters';

// A JSON file of the track's export by its name (`serializedPaths`: the files the serializer wrote for the viewer),
// fetched again every time: a change writes it again at the same path. Null when the export has none
export async function fetchExportJson(serializedPaths: string[], name: string): Promise<any | null> {
  const path = serializedPaths.find(x => x === name || x.endsWith(`/${name}`));
  if (!path) {
    return null;
  }
  const response = await fetch(path, { cache: 'no-store' });
  return response.ok ? response.json() : null;
}

// What a game's `loadLayout` read besides the layout (`TrackLayout.extra`)
export function layoutExtra<T>(layout: TrackLayout | null | undefined): T | null {
  return (layout?.extra as T) || null;
}
