import {
  OripPolygonPropertiesComponent,
  orixPolygonImages,
  tnfsTyreTextureFileName,
} from './orip-polygon-properties.component';
import { ChangeEntry } from '../../../../../services/changes.service';

const bytes = (name: string) => ({ $bytes: [...name.padEnd(8, '\0')].map(c => c.charCodeAt(0)) });

const material = (name: string, fileName: string, first = 0, count = 0) => ({
  name: bytes(name),
  file_name: fileName,
  textures: { first_polygon_texture: first, num_polygon_textures: count, per_polygon_textures: count > 0 },
});

describe('orixPolygonImages', () => {
  // as `orix_polygon_textures` (serializers/geometries.py)
  const data = {
    materials: [material('', 'BODY', 0, 2), material('', 'TRS1'), material('frntires', ''), material('tire4', 'Tir2')],
    polygon_textures: [
      { polygon_index: 0, file_name: 'J000' },
      { polygon_index: 2, file_name: 'J001' },
    ],
    polygons: [
      { material_index: 0 },
      { material_index: 0 },
      { material_index: 1 },
      { material_index: 1 },
      { material_index: 2 },
    ],
  };

  it('gives the polygons their own images, else their material image', () => {
    const { names, own } = orixPolygonImages(data, null);
    // polygon 1 has no item of its material; polygon 2 has one of another material; the tyre gets tire4's image
    expect(names).toEqual(['J000', null, 'J001', 'TRS1', 'Tir2']);
    expect([...own.entries()]).toEqual([
      [0, 0],
      [2, 1],
    ]);
  });

  it('leaves out the images the export lacks, by their exported names', () => {
    const { names } = orixPolygonImages(data, ['J000', 'tyr2']);
    expect(names).toEqual(['J000', null, null, null, 'Tir2']);
  });

  it('names the tyre images as the export does', () => {
    expect(['Tir1', 'tyr4', 'TIR3', 'Tir5', 'J000'].map(tnfsTyreTextureFileName)).toEqual([
      'tyr1',
      'tyr4',
      'tyr3',
      'Tir5',
      'J000',
    ]);
  });
});

describe('OripPolygonPropertiesComponent', () => {
  // the changes done in order on the data, as the backend does
  const applyChanges = (data: any, changes: ChangeEntry[]) => {
    for (const change of changes as any[]) {
      const path = change.id.split('__')[1].split('/');
      if (change.op === 'array_insert') {
        path.reduce((d: any, key: string) => d[key], data).splice(change.index, 0, change.value);
      } else {
        const key = path.pop();
        const parent = path.reduce((d: any, k: string) => d[k], data);
        expect(parent[key]).toEqual(change.oldValue);
        parent[key] = change.newValue;
      }
    }
  };

  it('gives the selected ORIX polygons an own image, those with one and those without', () => {
    // material A's items 0-1 (polygons 0 and 3), B's item 2 (polygon 2); polygon 1 of A has none
    const data = {
      materials: [material('', '', 0, 2), material('', '', 2, 1)],
      polygon_textures: [
        { polygon_index: 0, file_name: 'J000' },
        { polygon_index: 3, file_name: 'J003' },
        { polygon_index: 2, file_name: 'J002' },
      ],
      polygons: [{ material_index: 0 }, { material_index: 0 }, { material_index: 1 }, { material_index: 0 }],
    };
    const component = Object.create(OripPolygonPropertiesComponent.prototype);
    let changes: ChangeEntry[] = [];
    Object.assign(component, {
      resourceId: 'CAR.PSH',
      data: structuredClone(data),
      selected: [{ id: 1 }, { id: 2 }],
      textureNames: [],
      apply: (entries: ChangeEntry[]) => (changes = entries),
    });
    component.setOwnImage('NEW0');
    const result = structuredClone(data);
    applyChanges(result, changes);
    expect(result.polygon_textures.map(x => [x.polygon_index, x.file_name])).toEqual([
      [0, 'J000'],
      [3, 'J003'],
      [1, 'NEW0'],
      [2, 'NEW0'],
    ]);
    expect(result.materials.map(m => [m.textures.first_polygon_texture, m.textures.num_polygon_textures])).toEqual([
      [0, 3],
      [3, 1],
    ]);
  });
});
