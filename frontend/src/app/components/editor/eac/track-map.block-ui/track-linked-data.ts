import { LinkedFile } from '../../../../services/api/api-types';
import { MainService } from '../../../../services/main.service';
import { pathToId } from '../../../../utils/join-id';

// A linked file of a track (library/linked_files.py) a track editor's section reads and changes: its resource id,
// name and data
export interface TrackLinkedData {
  id: string;
  name: string;
  data: any;
}

// The linked file `key` of the track `resourceId` (as picked: `linkedFiles`, else as the backend reads it), loaded;
// null when the track has none
export async function trackLinkedData(
  main: MainService,
  resourceId: string,
  linkedFiles: LinkedFile[] | undefined,
  key: string,
): Promise<TrackLinkedData | null> {
  const files = linkedFiles?.length ? linkedFiles : await main.api.linkedFiles(resourceId);
  const path = files.find(x => x.key === key)?.path;
  if (!path) {
    return null;
  }
  const id = pathToId(path);
  return { id, name: path.split('/').pop()!, data: await main.api.retrieveValue(id) };
}
