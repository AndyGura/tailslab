import { BlockData, BlockSchema, Resource } from '../../types';
import { joinId } from '../../../../utils/join-id';

// Spatial edits (library/spatial_edit.py): a block declares in its schema `spatial_edit` the kinds of things which can
// be moved in a 3D viewport. Positions and rotations are in the coordinates of the files the block's serializer
// writes for the viewer (export space, Z up), so the viewer needs no knowledge of the game.

export interface SpatialEditKind {
  kind: string;
  title: string;
  description?: string;
  // gizmo axes ("xyz", "z", ""), export space
  translate_axes: string;
  rotate_axes: string;
  // moving a handle drags the mesh vertices at its position (a preview until the files are written again)
  deforms_mesh?: boolean;
  // handles with `match` are picked by clicking the objects drawing them
  pick_entities?: boolean;
  // the handles are polygons of the handles of this kind: picked by their faces, a selected polygon selects its
  // vertices, which are what moves (and the kind the moves are sent as)
  polygons_of?: string;
  // the vertices have normals (`MeshSpatialEditable.mesh_has_normals`): shown, typed and recalculated in the model
  // editor
  normals?: boolean;
  // points inside a model (an FCE's dummies): markers show through it, picks ignore it, every handle is shown whatever
  // meshes are hidden
  see_through?: boolean;
  // a Material icon name: the handles are points nothing else draws (light sources, sound sources...), drawn as that
  // icon at a fixed size on the screen, over everything; the track viewer shows them in every mode
  icon?: string;
  // the handles are the points of a route (a world's race route): the track viewer adds (double-click), inserts and
  // deletes them and changes the route (`spatialAction`)
  route?: boolean;
  // a move changes other handles of the kind too, in any chunk, and reloads no chunk (an NFS HP2 PC path's end takes the
  // ends joined to it): the track viewer reads the handles of every loaded chunk again after a change
  moves_others?: boolean;
}

export interface SpatialHandle {
  id: string;
  chunk: number;
  position: [number, number, number];
  // quaternion [x, y, z, w], null for a kind without rotation
  rotation: [number, number, number, number] | null;
  label: string;
  // the data shown for the selected handle, relative to the block
  data_path?: string | null;
  // the part of the model it belongs to (`MeshSpatialEditable`), matched to the meshes of the model editor's
  // `meshPartFunction`; a handle of a `see_through` kind (a car part's dummy) is shown while a mesh of its part is
  part?: string | null;
  // a vertex's normal, export space (a kind with `normals`)
  normal?: [number, number, number] | null;
  // a vertex with split normals (`mesh_vertex_split_normals`): the normals of its corner groups, `normal` is the first
  normals?: [number, number, number][] | null;
  // properties of the exported dummy drawing the handle
  match?: { [key: string]: any };
  // a polygon (a handle of a `polygons_of` kind): its corners in the order of the drawn (front, counter-clockwise)
  // side, the ids of the handles of its corners, whether it is drawn from both sides
  corners?: [number, number, number][];
  vertices?: string[];
  two_sided?: boolean;
  // a polygon's corners taking their texture coordinates from items of their own (`mesh_polygon_uvs`): per corner
  // where its texture coordinate is and whether other polygons' corners use it, null for a corner without one
  uvs?: (SpatialUv | null)[];
  // values of a polygon without data of its own (a triangle of a strip), for the format's polygon properties
  // (`mesh_polygon_properties`)
  properties?: { [key: string]: any } | null;
  // the levels of detail drawing it (a track's terrain vertex): the track viewer shows it while one of them is
  lods?: number[] | null;
  // its data in another resource than the block (an NFSMW world's object: a scenery instance of the stream file)
  resource_id?: string | null;
  // what the GUI shows about it besides its data (an NFSMW world's object: its definition, meshes, flags)
  details?: { [key: string]: any } | null;
}

// A polygon corner's texture coordinate: the data path of its {u, v} item, or, for a model keeping its vertices in raw
// bytes, the path of the bytes field, where its two little-endian floats are in it (`order`: "vu" when v comes first,
// NFS HP2 PS2's odd vertices) and their values
export interface SpatialUv {
  shared: boolean;
  path?: string;
  bytes_path?: string;
  offset?: number;
  order?: 'uv' | 'vu';
  u?: number;
  v?: number;
}

// A handle's new transform, sent to the backend
export interface SpatialMoveRequest {
  id: string;
  position: number[];
  rotation: number[] | null;
}

export interface SpatialMoveResult {
  // the handles as the file holds them, in the order of the moves
  handles: SpatialHandle[];
  changed: boolean;
}

// What an action of a kind (`spatialAction`: a route's point added, deleted...) did: the handles to select
export interface SpatialActionResult {
  changed: boolean;
  ids?: string[];
  // the NFS HP2 PC racing line's falloff (the action 'falloff')
  points?: number;
}

// A texture or model a selected thing draws (`spatialTextures`, `spatialModels`, library/texture_refs.py): its resource
// in the file holding it, which "Edit texture" / "Edit model" opens in its tab and selects (`MainService.revealResource`);
// `missing`: why it is not found; `watch_id`: the resource whose changes change it as drawn (a Black Box texture's pack)
export interface AssetRef {
  name: string;
  resource_id: string | null;
  missing: string | null;
  watch_id: string | null;
}

// A race a world's race can be saved as (`trackSlots`)
export interface TrackSlot {
  race: number;
  name: string;
  kind: string;
  // its file, written by `saveTrack`
  path: string;
  exists: boolean;
  // the opened race (saved with Save)
  current: boolean;
}

// A vertex's new normal, export space, sent to the backend (made a unit vector there); a vertex with split normals may
// have those of its corner groups instead (null: unchanged)
export interface MeshNormalRequest {
  id: string;
  normal?: [number, number, number];
  normals?: ([number, number, number] | null)[];
}

// The normals of a vertex handle: those of its corner groups (split normals), else its one
export function handleNormals(handle: SpatialHandle): [number, number, number][] {
  return handle.normals ?? (handle.normal ? [handle.normal] : []);
}

// The track viewer's partial export (serializers/common/chunk_export.py)
export interface ChunkExportResult {
  // folder of the chunk files, relative to the static folder
  path: string;
  chunk_count: number;
  chunks: { [index: string]: { fingerprint: string; files: string[]; position: [number, number, number] } };
  // the files of the whole track (layout, overlays), written again on every call
  files?: string[];
}

export function spatialEditKinds(schema: any): SpatialEditKind[] {
  return (schema?.spatial_edit as SpatialEditKind[]) || [];
}

// The word for `count` handles of a kind: its key in words for one ("vertex", "dummy"), its title for more
export function handleNoun(kind: SpatialEditKind, count: number): string {
  return count === 1 ? kind.kind.replace(/_/g, ' ') : kind.title.toLowerCase();
}

// The kind whose handles are moved when `kind` is active: its `polygons_of` kind, else itself
export function movedKind(kind: SpatialEditKind): string {
  return kind.polygons_of || kind.kind;
}

// The data at `path` (relative to the block) as a resource for a block UI, with its schema
export function dataPathResource(blockId: string, data: BlockData, schema: BlockSchema, path: string): Resource {
  for (const key of path.split('/')) {
    if (schema?.possible_resource_schemas && key === 'data') {
      // a delegate block's data: {choice_index, data}
      schema = schema.possible_resource_schemas[data?.choice_index];
    } else {
      schema = schema?.fields
        ? schema.fields.find((f: { name: string; schema: BlockSchema }) => f.name === key)?.schema
        : schema?.child_schema;
    }
    data = data?.[key] ?? data?.[+key];
  }
  return { id: joinId(blockId, path), data, schema, name: '' };
}

// Loads the lazy parts (unloaded archive entries, bundle chunks: `__lazy__` stubs, `MainService.ensureLoaded`) on the
// way to `path` (relative to the block) of the block's data, so that `dataPathResource` finds its values
export async function ensureDataPath(
  main: { ensureLoaded(id: string, stub: any): Promise<void> },
  blockId: string,
  data: BlockData,
  path: string,
): Promise<void> {
  let value: any = data;
  const keys: string[] = [];
  for (const key of path.split('/')) {
    keys.push(key);
    value = value?.[key] ?? value?.[+key];
    await main.ensureLoaded(joinId(blockId, ...keys), value);
  }
}

// The data of a handle (its `data_path`, relative to the block) as a resource for a block UI, with its schema
export function handleResource(blockId: string, data: BlockData, schema: BlockSchema, handle: SpatialHandle): Resource {
  return dataPathResource(blockId, data, schema, handle.data_path!);
}
