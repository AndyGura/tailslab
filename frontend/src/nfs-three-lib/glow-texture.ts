import { DataTexture, LinearFilter, RGBAFormat, SRGBColorSpace } from 'three';

/**
 * A white round glow of 32 x 32 texels, its alpha (1 - r)^2 at r of its radius from its centre: drawn where a game's
 * glow image is not loaded (or missing). `linear`: filtered linearly (a DataTexture's filters are nearest)
 */
export function roundGlowTexture(linear = false): DataTexture {
  const size = 32;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const r = Math.hypot(x + 0.5 - size / 2, y + 0.5 - size / 2) / (size / 2);
      data.set([255, 255, 255, Math.round(255 * Math.max(1 - r, 0) ** 2)], (y * size + x) * 4);
    }
  }
  const texture = new DataTexture(data, size, size, RGBAFormat);
  texture.colorSpace = SRGBColorSpace;
  if (linear) {
    texture.magFilter = LinearFilter;
    texture.minFilter = LinearFilter;
  }
  texture.needsUpdate = true;
  return texture;
}

let sharedGlow: DataTexture | null = null;

/** One roundGlowTexture for every glow without its image (never disposed) */
export const sharedRoundGlow = (): DataTexture => (sharedGlow ??= roundGlowTexture());
