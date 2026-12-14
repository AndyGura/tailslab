import { packTextureRow, packTextureStats } from './texture-pack.block-ui.component';

describe('packTextureStats', () => {
  it('shows the stored format and the mipmaps of a texture', () => {
    expect(
      packTextureStats({ name: 'AIRFRONT', path: 'p', format: '4-bit, 16 colours · swizzled', mipmaps: 3 }),
    ).toEqual([
      { label: 'Format', value: '4-bit, 16 colours · swizzled' },
      { label: 'Mipmaps', value: '3' },
    ]);
    expect(packTextureStats({ name: 'BAR', path: 'p', format: 'DXT1', mipmaps: 0 })).toEqual([
      { label: 'Format', value: 'DXT1' },
    ]);
  });
});

describe('packTextureRow', () => {
  it('lists a texture by its name and size, keyed by its path', () => {
    expect(packTextureRow({ name: 'AIRFRONT', path: 'p/1', width: 64, height: 32 })).toEqual(
      jasmine.objectContaining({ key: 'p/1', label: 'AIRFRONT', detail: '64x32', icon: 'image' }),
    );
    expect(packTextureRow({ name: 'BAR', path: 'p/2', error: 'unknown format' })).toEqual(
      jasmine.objectContaining({ detail: null, icon: 'broken_image' }),
    );
  });
});
