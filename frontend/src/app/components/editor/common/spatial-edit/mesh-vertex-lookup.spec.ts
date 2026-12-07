import { BufferAttribute, BufferGeometry, Group, Mesh, Vector3 } from 'three';
import { MeshVertexLookup, moveMeshVertices } from './mesh-vertex-lookup';

function mesh(positions: number[]): Mesh {
  return new Mesh(new BufferGeometry().setAttribute('position', new BufferAttribute(new Float32Array(positions), 3)));
}

describe('MeshVertexLookup', () => {
  it('should find the copies of a vertex in every mesh, in world space, and move them', () => {
    const root = new Group();
    const a = mesh([0, 0, 0, 1, 0, 0, 0, 1, 0]);
    // the same corner (1, 0, 0) in a mesh placed 1 m along x
    const b = mesh([0, 0, 0, 5, 5, 5, 0.0001, 0, 0]);
    b.position.set(1, 0, 0);
    root.add(a, b);
    const lookup = new MeshVertexLookup([root], 0.005);
    const found = lookup.find(new Vector3(1, 0, 0));
    expect(found.map(v => [v.mesh === a ? 'a' : 'b', v.index])).toEqual([
      ['a', 1],
      ['b', 0],
      ['b', 2],
    ]);
    moveMeshVertices(found, new Vector3(2, 0, 0));
    expect(a.geometry.getAttribute('position').getX(1)).toBeCloseTo(2, 6);
    expect(b.geometry.getAttribute('position').getX(0)).toBeCloseTo(1, 6);
    expect(lookup.find(new Vector3(9, 9, 9))).toEqual([]);
  });
});
