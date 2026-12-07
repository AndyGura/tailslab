import { BufferAttribute, Mesh, Object3D, Vector3 } from 'three';

// A vertex of a loaded mesh
export interface MeshVertexRef {
  mesh: Mesh;
  attribute: BufferAttribute;
  index: number;
}

/**
 * The vertices of loaded meshes by position, for previewing a move of handles before the files are written again: an
 * exported model splits its vertices by mesh and material (and three.js OBJLoader by triangle corner), so one vertex of
 * the data has copies, all at its position. Positions are world positions, found within `maxDistance`
 */
export class MeshVertexLookup {
  private readonly cells = new Map<string, { ref: MeshVertexRef; position: Vector3 }[]>();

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
        for (let index = 0; index < attribute.count; index++) {
          position.fromBufferAttribute(attribute, index).applyMatrix4(o.matrixWorld);
          const key = this.key(position, 0, 0, 0);
          let cell = this.cells.get(key);
          if (!cell) {
            this.cells.set(key, (cell = []));
          }
          cell.push({ ref: { mesh: o, attribute, index }, position: position.clone() });
        }
      });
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
