import { orixPolygonImages, tnfsTyreTextureFileName } from './orip-polygon-properties.component';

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
