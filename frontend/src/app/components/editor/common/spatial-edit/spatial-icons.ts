import { CanvasTexture, Color, Points, PointsMaterial, BufferGeometry, BufferAttribute } from 'three';
import { OVERLAY_HANDLES_RENDER_ORDER } from './overlay-render-order';

// The icons of the handles of a kind with an `icon` (a Material icon name: lights, sound sources, cameras... points
// nothing else draws), in CSS pixels whatever their distance
export const ICON_SIZE = 22;

const TEXTURE_SIZE = 64;
const FONT = `${Math.round(TEXTURE_SIZE * 0.62)}px "Material Icons"`;
const textures = new Map<string, CanvasTexture>();

// A white glyph of the icon on a dark disc (a material's colour tints the glyph: hovered, selected), drawn again
// once the icon font is loaded
export function iconTexture(icon: string): CanvasTexture {
  let texture = textures.get(icon);
  if (texture) {
    return texture;
  }
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = TEXTURE_SIZE;
  const draw = () => {
    const ctx = canvas.getContext('2d')!;
    const half = TEXTURE_SIZE / 2;
    ctx.clearRect(0, 0, TEXTURE_SIZE, TEXTURE_SIZE);
    ctx.beginPath();
    ctx.arc(half, half, half - 3, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(20, 20, 20, 0.85)';
    ctx.fill();
    ctx.lineWidth = 3;
    ctx.strokeStyle = '#ffffff';
    ctx.stroke();
    ctx.fillStyle = '#ffffff';
    ctx.font = FONT;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(icon, half, half + 1);
  };
  draw();
  texture = new CanvasTexture(canvas);
  textures.set(icon, texture);
  const loaded = texture;
  document.fonts
    ?.load(FONT)
    .then(() => {
      draw();
      loaded.needsUpdate = true;
    })
    .catch(() => {});
  return texture;
}

// Points drawing `icon` at positions, `size` CSS pixels, tinted `color`; over everything unless `depthTest`
export function iconPoints(icon: string, color: number, size = ICON_SIZE, depthTest = false): Points {
  const points = new Points(
    new BufferGeometry(),
    new PointsMaterial({
      size,
      sizeAttenuation: false,
      color: new Color(color),
      map: iconTexture(icon),
      alphaTest: 0.1,
      depthTest,
      transparent: true,
    }),
  );
  points.frustumCulled = false;
  points.renderOrder = depthTest ? 0 : OVERLAY_HANDLES_RENDER_ORDER;
  return points;
}

// The points' positions
export function setPointPositions(points: Points, positions: [number, number, number][]) {
  const array = new Float32Array(positions.length * 3);
  positions.forEach((p, i) => array.set(p, i * 3));
  points.geometry.dispose();
  points.geometry = new BufferGeometry().setAttribute('position', new BufferAttribute(array, 3));
}
