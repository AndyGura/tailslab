"""Writes the night sky of the GUI's 3D viewers (`frontend/src/assets/editor/sky/night_<face>.jpg`, `viewer-sky.ts`
`VIEWER_NIGHT_SKY`): the six faces of a cube map of the panorama "Hansaplatz" of Poly Haven (CC0,
https://polyhaven.com/a/hansaplatz; a city street at night, its lights lighting the models, an open paved square around
the camera for the ground projection: nothing near it to smear over the ground), tone mapped (Reinhard, exposure
`EXPOSURE`) to sRGB. The faces are named after the world direction they show (gg-web-engine's Z-up `CubeTextureFaces`:
the side faces' top edge towards +Z, `pz`'s towards +Y, `nz`'s towards -Y), each seen from inside the cube; the
panorama's centre (the lit shop fronts) is towards `CENTRE_LONGITUDE`. Also `night_panorama.jpg`, the panorama itself tone
mapped alike (equirectangular, `PANORAMA_SIZE`): the model editor's ground-projected sky. Run by hand (it downloads the
panorama), not by CI: `python generate_viewer_night_sky.py`"""

import os
import urllib.request

import numpy as np
from PIL import Image

URL = 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/hansaplatz_2k.hdr'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'frontend', 'src', 'assets', 'editor', 'sky')
FACE_SIZE = 512
PANORAMA_SIZE = (2048, 1024)
EXPOSURE = 1.0
# the direction (radians counterclockwise from +X, seen from above) the panorama's centre is shown in
CENTRE_LONGITUDE = np.pi / 2

# per face: (forward, right, up) of the view showing it from inside the cube
FACES = {
    'px': ((1, 0, 0), (0, -1, 0), (0, 0, 1)),
    'nx': ((-1, 0, 0), (0, 1, 0), (0, 0, 1)),
    'py': ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
    'ny': ((0, -1, 0), (-1, 0, 0), (0, 0, 1)),
    'pz': ((0, 0, 1), (-1, 0, 0), (0, 1, 0)),
    'nz': ((0, 0, -1), (-1, 0, 0), (0, -1, 0)),
}


def read_hdr(data: bytes) -> np.ndarray:
    """Radiance RGBE (.hdr) with run-length scanlines: linear RGB, float32 (h, w, 3)"""
    pos = 0
    while True:
        end = data.index(b'\n', pos)
        line = data[pos:end]
        pos = end + 1
        if line.startswith((b'-Y ', b'+Y ')):
            parts = line.split()
            height, width = int(parts[1]), int(parts[3])
            break
    rgbe = np.zeros((height, width, 4), dtype=np.uint8)
    for y in range(height):
        if data[pos] != 2 or data[pos + 1] != 2:
            raise ValueError('Only run-length scanlines are read')
        pos += 4
        for c in range(4):
            x = 0
            while x < width:
                n = data[pos]
                pos += 1
                if n > 128:
                    n -= 128
                    rgbe[y, x : x + n, c] = data[pos]
                    pos += 1
                else:
                    rgbe[y, x : x + n, c] = np.frombuffer(data, np.uint8, n, pos)
                    pos += n
                x += n
    e = rgbe[..., 3].astype(np.int32)
    scale = np.where(e > 0, np.ldexp(1.0, e - 136), 0.0).astype(np.float32)
    return rgbe[..., :3].astype(np.float32) * scale[..., None]


def face(panorama: np.ndarray, forward, right, up) -> np.ndarray:
    """A cube face of the equirectangular panorama: linear RGB (FACE_SIZE, FACE_SIZE, 3), bilinear samples"""
    height, width, _ = panorama.shape
    s = (np.arange(FACE_SIZE) + 0.5) / FACE_SIZE * 2 - 1
    sx, sy = np.meshgrid(s, s)
    d = np.array(forward)[None, None] + sx[..., None] * np.array(right) - sy[..., None] * np.array(up)
    longitude = np.arctan2(d[..., 1], d[..., 0])
    latitude = np.arctan2(d[..., 2], np.hypot(d[..., 0], d[..., 1]))
    # seen from inside: turning clockwise (seen from above) moves right in the panorama
    u = ((0.5 - (longitude - CENTRE_LONGITUDE) / (2 * np.pi)) % 1.0) * width - 0.5
    v = (0.5 - latitude / np.pi) * height - 0.5
    x0, y0 = np.floor(u).astype(int), np.clip(np.floor(v).astype(int), 0, height - 1)
    fx, fy = (u - x0)[..., None], np.clip(v - y0, 0, 1)[..., None]
    x1, y1 = (x0 + 1) % width, np.clip(y0 + 1, 0, height - 1)
    x0 %= width
    top = panorama[y0, x0] * (1 - fx) + panorama[y0, x1] * fx
    bottom = panorama[y1, x0] * (1 - fx) + panorama[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def to_srgb(linear: np.ndarray) -> np.ndarray:
    """Reinhard tone mapping at EXPOSURE, then the sRGB transfer: 8-bit"""
    x = np.clip(linear * EXPOSURE, 0, None)
    x = x / (1 + x)
    x = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)


def main():
    with urllib.request.urlopen(URL) as response:
        panorama = read_hdr(response.read())
    os.makedirs(OUT, exist_ok=True)
    for name, axes in FACES.items():
        Image.fromarray(to_srgb(face(panorama, *axes))).save(os.path.join(OUT, f'night_{name}.jpg'), quality=85)
        print('Written', os.path.join(OUT, f'night_{name}.jpg'))
    image = Image.fromarray(to_srgb(panorama)).resize(PANORAMA_SIZE, Image.Resampling.LANCZOS)
    image.save(os.path.join(OUT, 'night_panorama.jpg'), quality=85)
    print('Written', os.path.join(OUT, 'night_panorama.jpg'))


if __name__ == '__main__':
    main()
