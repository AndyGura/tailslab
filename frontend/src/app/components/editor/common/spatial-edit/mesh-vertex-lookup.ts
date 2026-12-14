import { BufferAttribute, Mesh, Object3D, Vector3 } from 'three';

// A vertex of a loaded mesh
export interface MeshVertexRef {
  mesh: Mesh;
  attribute: BufferAttribute;
  index: number;
}

type LookupEntry = { ref: MeshVertexRef; position: Vector3 };

/**
 * The vertices of loaded meshes by position, for previewing a move of handles before the files are written again: an
 * exported model splits its vertices by mesh and material (and three.js OBJLoader by triangle corner), so one vertex of
 * the data has copies, all at its position. Positions are world positions, found within `maxDistance`
 */
export class MeshVertexLookup {
  private readonly cells = new Map<string, LookupEntry[]>();
  // the entries of a position attribute, by vertex index
  private readonly entries = new Map<BufferAttribute, LookupEntry[]>();

  constructor(
    roots: Object3D[],
    private readonly maxDistance: number,
  ) {
    const position = new Vector3();
    for (const root of roots) {
      root.updateMatrixWorld(true);
      root.traverse(o => {
        if (!(o instanceof Mesh)) return;
        const attribute = o.geometry.getAttribute('position') as BufferAttribute;
        const entries: LookupEntry[] = [];
        this.entries.set(attribute, entries);
        for (let index = 0; index < attribute.count; index++) {
          position.fromBufferAttribute(attribute, index).applyMatrix4(o.matrixWorld);
          const entry = { ref: { mesh: o, attribute, index }, position: position.clone() };
          entries.push(entry);
          this.file(entry);
        }
      });
    }
  }

  // The vertices `refs` found again at the positions their meshes hold now (moved by `moveMeshVertices`)
  update(refs: MeshVertexRef[]) {
    const position = new Vector3();
    for (const ref of refs) {
      const entry = this.entries.get(ref.attribute)?.[ref.index];
      if (!entry) continue;
      position.fromBufferAttribute(ref.attribute, ref.index).applyMatrix4(ref.mesh.matrixWorld);
      const key = this.key(entry.position, 0, 0, 0);
      if (key !== this.key(position, 0, 0, 0)) {
        const cell = this.cells.get(key)!;
        cell.splice(cell.indexOf(entry), 1);
        entry.position.copy(position);
        this.file(entry);
      } else {
        entry.position.copy(position);
      }
    }
  }

  // The mesh vertices at a world position
  find(position: Vector3): MeshVertexRef[] {
    const found: MeshVertexRef[] = [];
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        for (let dz = -1; dz <= 1; dz++) {
          for (const entry of this.cells.get(this.key(position, dx, dy, dz)) || []) {
            if (entry.position.distanceTo(position) < this.maxDistance) {
              found.push(entry.ref);
            }
          }
        }
      }
    }
    return found;
  }

  private file(entry: LookupEntry) {
    const key = this.key(entry.position, 0, 0, 0);
    let cell = this.cells.get(key);
    if (!cell) {
      this.cells.set(key, (cell = []));
    }
    cell.push(entry);
  }

  private key(p: Vector3, dx: number, dy: number, dz: number): string {
    const s = this.maxDistance;
    return `${Math.floor(p.x / s) + dx},${Math.floor(p.y / s) + dy},${Math.floor(p.z / s) + dz}`;
  }
}

// Puts mesh vertices at a world position; returns the meshes changed (their bounding spheres need an update)
export function moveMeshVertices(refs: MeshVertexRef[], position: Vector3, changed: Set<Mesh> = new Set()): Set<Mesh> {
  const local = new Vector3();
  for (const v of refs) {
    v.mesh.worldToLocal(local.copy(position));
    v.attribute.setXYZ(v.index, local.x, local.y, local.z);
    v.attribute.needsUpdate = true;
    changed.add(v.mesh);
  }
  return changed;
}
