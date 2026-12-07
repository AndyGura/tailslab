import { packTextureStats } from './texture-pack.block-ui.component';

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
