"""
Textures of a PlayStation TNFS track (`Z<track>.TRI` of SLUS-00204 and of Over Drivin' Skyline Memorial), as the game
finds them in the PSH files of the track: `tnfs_psx_track_textures` is a port of the texture loader of SLUS_002.04
0x80044e5c (the same in SLPS_010.24), called by the race setup 0x800485d0 with `Z<track>R.PSH` in rally mode, then with
`Z<track><A|B|C>.PSH` of the time of day.
"""

from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

# terrain textures 0..47, three variants (A, B, C: `texture_id` % 3) each, `texture_id` // 3 the texture
TNFS_PSX_TRACK_TEXTURES = 48
# prop bitmaps `00`..`63` (`resource_id` // 4 of a bitmap's description)
TNFS_PSX_PROP_BITMAPS = 64


class TnfsPsxTrackTextures(NamedTuple):
    """The images the game draws: `terrain` by texture id (0..143: texture * 3 + variant; the fence's `texture_id` + 32
    too), `bitmaps` by prop bitmap index; each (index of the PSH in the list given, image name)"""

    terrain: Dict[int, Tuple[int, str]]
    bitmaps: Dict[int, Tuple[int, str]]


def tnfs_psx_track_textures(pshs: Iterable[Iterable[str]]) -> TnfsPsxTrackTextures:
    """The images of the track's PSH files `pshs` (the image names of each, in loading order: the rally PSH, then the
    time of day's) by texture id. Each file fills the ids still empty: the texture i, variant v from `%02d%c0` (else
    `%02d%c1`), the prop bitmap i from `%02d00`; then the image `ga00` takes the ids of the texture after the last one it
    found and `ga01` those of the next one (the fences), each when the ids of the texture after it are empty, as the
    game checks it"""
    terrain: Dict[int, Tuple[int, str]] = {}
    bitmaps: Dict[int, Tuple[int, str]] = {}
    for k, names in enumerate(pshs):
        names = set(names)
        last = 0
        for i in range(TNFS_PSX_TRACK_TEXTURES):
            for v in range(3):
                if i * 3 + v in terrain:
                    continue
                for suffix in '01':
                    name = f'{i:02}{"ABC"[v]}{suffix}'
                    if name in names:
                        terrain[i * 3 + v] = (k, name)
                        last = i
                        break
        for i in range(TNFS_PSX_PROP_BITMAPS):
            if i not in bitmaps and f'{i:02}00' in names:
                bitmaps[i] = (k, f'{i:02}00')
        for offset, name in ((1, 'ga00'), (2, 'ga01')):
            if (last + offset + 1) * 3 in terrain or name not in names:
                break
            for v in range(3):
                terrain[(last + offset) * 3 + v] = (k, name)
    return TnfsPsxTrackTextures(terrain, bitmaps)


def tnfs_psx_bitmap_index(resource_id: int, frame: int = 0) -> int:
    """The prop bitmap a bitmap description's `resource_id` draws (frame `frame` of an animated one): gfx_track_draw_objects
    0x80046618 takes ((resource_id + frame * 4) & 0x1fc) / 4"""
    return ((resource_id + frame * 4) & 0x1FC) // 4


def psh_image_names(psh_data: Optional[dict]) -> List[str]:
    """The names of the images of a PSH (`ShppBlock` data), [] for none"""
    if not psh_data:
        return []
    return [child['alias'] for child in psh_data.get('children') or []]
