"""How nfs2sea.exe, the 3Dfx (Glide) build of NFS2 SE, draws a track (nfs-web
decomp/nfs2/port-work/track-look/NOTES.md), for `TrkMapSerializer`'s export and the GUI's `Nfs2TrackMapEntity`
(nfs-three-lib `nfs2-track-shading.ts`): the corner shades of the polygons, the texture kinds and animations, the fog
by the camera's slice, the gamma. The software renderer (nfs2sen.exe) shades and colours otherwise (8-bit palettes)."""

import re
from typing import Dict, List, Optional, Tuple

# change it when "track_shading.json" changes for the same data
NFS2_TRACK_SHADING_FORMAT_VERSION = 1

# The gamma nfs2sea.exe sets at the race start (0x4086b7: 1.5 -> 0x4d4d20, R3dfx_SetState 0x65:
# grGammaCorrectionValue; the in-race keys change it between 1.0 and 2.3): the screen shows x ^ (1 / 1.5)
NFS2_GAMMA = 1.5
# The alpha test of every polygon (R3dfx_SetState 8 = 2 at the init 0x497318: GREATER 0x10): the colour key texels
# (0565 0x7c0, alpha 0 in the export) are dropped
NFS2_ALPHA_REFERENCE = 0x10
# The sim ticks per second: the texture animations' clock (frame = (g_sim_tick / delay) % frames)
NFS2_SIM_TICKS_PER_SECOND = 64
# A polygon's `texture2` that draws every corner at the brightest shade: the shades of animated textures (0x4483c7)
# and of special props (FUN_004473e0 type 4, 0x44837b) are this
NFS2_UNSHADED = 0xFFFF


def nfs2_shade_grey(shade: int) -> int:
    """The vertex colour (grey 0..255) of a corner shade 0..7 (R3dfx_PolyQuad 0x42b6b0: s x 0x18 + 0x32, 50..218)"""
    return shade * 0x18 + 0x32


def nfs2_slot_greys(texture2: int) -> List[int]:
    """The vertex colours (grey 0..255) of the 4 slots of a polygon record (+0xc..+0x18) from a TRK polygon's
    `texture2` (record +0x20, BWorld 0x448357): slot k has the shade of bits 4 + 3k .. 6 + 3k (R3dfx_PolyQuad 0x42b6b0);
    bits 0..3 are not read"""
    return [nfs2_shade_grey((texture2 >> (4 + 3 * k)) & 7) for k in range(4)]


def nfs2_polygon_corner_colors(texture2: int) -> List[List[float]]:
    """Vertex colours [r, g, b] (0..1) of a TRK / prop polygon's vertices 0..3 (its `vertices`) from its `texture2`:
    vertex j is slot j ^ 1 (the slots are vertices [v1, v0, v3, v2], BWorld 0x448290), `nfs2_slot_greys`. NFS2 (not
    SE) polygons have 0xffff: every corner 218"""
    greys = nfs2_slot_greys(texture2)
    return [[greys[j ^ 1] / 255] * 3 for j in range(4)]


# The fog of a track by number (TR<nn>), set at the race start (Hrz_SetTrackFog 0x42cd64): grFogColorValue (ARGB,
# grSstWinOpen's colour format 0) and the densities d0, d1 of the 20 fog tables (guFogGenerateExp, table i of the
# density d0 + i x (d1 - d0) / 20, 0x42cf30); tracks 1 and 3 and above 8 the default case
NFS2_TRACK_FOG: Dict[int, Tuple[int, float, float]] = {
    0: (0x000204, 0.008, 0.028),
    2: (0xCC6134, 0.002, 0.022),
    4: (0x848284, 0.002, 0.022),
    5: (0x7D8084, 0.003, 0.023),
    6: (0xBDBD86, 0.002, 0.022),
    7: (0x848284, 0.005, 0.025),
    8: (0x000204, 0.003, 0.023),
}
NFS2_DEFAULT_TRACK_FOG = (0x848284, 0.003, 0.023)
NFS2_FOG_TABLES = 20

# The slices whose fog differs from the track's (its colour, table 0), as FUN_00429170 picks it every frame for the
# main view by the camera's slice ([0x5117c4]): (first slice, last slice, colour, table), by track number. Made by
# nfs-web decomp/nfs2/port-work/track-look/fog_zones.py from the function's disassembly
NFS2_FOG_ZONES: Dict[int, List[Tuple[int, int, int, int]]] = {
    0: [
        (481, 485, 0x060606, 0),
        (486, 490, 0x080808, 0),
        (491, 495, 0x0C0C0C, 0),
        (496, 500, 0x0D0D0D, 0),
        (501, 505, 0x0E0E0E, 0),
        (506, 508, 0x101010, 0),
        (509, 510, 0x181818, 0),
        (511, 515, 0x202020, 0),
        (516, 520, 0x282828, 0),
        (521, 530, 0x2E2E2E, 0),
        (531, 540, 0x383838, 0),
        (541, 545, 0x3B3B3B, 0),
        (546, 547, 0x3C3C3C, 0),
        (548, 548, 0x3D3D3D, 0),
        (549, 582, 0x3E3E3E, 0),
        (583, 583, 0x3D3D3D, 0),
        (584, 584, 0x3C3C3C, 0),
        (585, 589, 0x3B3B3B, 0),
        (590, 599, 0x383838, 0),
        (600, 609, 0x2E2E2E, 0),
        (610, 614, 0x282828, 0),
        (615, 619, 0x202020, 0),
        (620, 626, 0x181818, 0),
        (627, 629, 0x0E0E0E, 0),
        (630, 639, 0x0D0D0D, 0),
        (640, 644, 0x0C0C0C, 0),
        (645, 654, 0x080808, 0),
    ],
    4: [
        (576, 578, 0x828484, 1),
        (579, 580, 0x828485, 2),
        (581, 583, 0x828486, 3),
        (584, 585, 0x828487, 4),
        (586, 588, 0x828488, 6),
        (589, 590, 0x828489, 7),
        (591, 593, 0x82848A, 8),
        (594, 595, 0x82848B, 9),
        (596, 598, 0x82848C, 10),
        (599, 600, 0x82848D, 11),
        (601, 603, 0x82848E, 12),
        (604, 605, 0x82848F, 13),
        (606, 752, 0x828490, 14),
        (753, 753, 0x82848F, 13),
        (754, 754, 0x82848E, 12),
        (755, 755, 0x82848D, 11),
        (756, 756, 0x82848C, 10),
        (757, 757, 0x82848B, 9),
        (758, 758, 0x82848A, 8),
        (759, 759, 0x828489, 7),
        (760, 760, 0x828488, 6),
        (761, 761, 0x828487, 4),
        (762, 762, 0x828486, 3),
        (763, 763, 0x828485, 2),
        (764, 764, 0x828484, 1),
        (1038, 1038, 0x838283, 0),
        (1039, 1039, 0x828182, 0),
        (1040, 1040, 0x818081, 0),
        (1041, 1041, 0x7F7F7F, 0),
        (1042, 1042, 0x737373, 0),
        (1043, 1043, 0x676767, 0),
        (1044, 1044, 0x5B5B5B, 0),
        (1045, 1045, 0x4F4F4F, 0),
        (1046, 1046, 0x434343, 0),
        (1047, 1047, 0x373737, 0),
        (1048, 1048, 0x2B2B2B, 0),
        (1049, 1049, 0x1F1F1F, 0),
        (1050, 1050, 0x131313, 0),
        (1051, 1051, 0x070707, 0),
        (1052, 1052, 0x030303, 0),
        (1053, 1053, 0x030303, 1),
        (1054, 1054, 0x030303, 2),
        (1055, 1055, 0x030303, 3),
        (1056, 1056, 0x030303, 4),
        (1057, 1057, 0x030303, 5),
        (1058, 1058, 0x030303, 6),
        (1059, 1059, 0x030303, 7),
        (1060, 1060, 0x030303, 8),
        (1061, 1061, 0x030303, 9),
        (1062, 1062, 0x030303, 10),
        (1063, 1280, 0x030303, 11),
        (1281, 1281, 0x180506, 10),
        (1282, 1282, 0x280906, 10),
        (1283, 1283, 0x380D06, 10),
        (1284, 1284, 0x481106, 10),
        (1285, 1285, 0x581506, 10),
        (1286, 1286, 0x681906, 10),
        (1287, 1287, 0x781D06, 10),
        (1288, 1288, 0x882106, 10),
        (1289, 1289, 0x982506, 10),
        (1290, 1340, 0xA82906, 10),
        (1341, 1341, 0x982506, 10),
        (1342, 1342, 0x882106, 10),
        (1343, 1343, 0x781D06, 10),
        (1344, 1344, 0x681906, 10),
        (1345, 1345, 0x581506, 10),
        (1346, 1346, 0x481106, 10),
        (1347, 1347, 0x380D06, 10),
        (1348, 1348, 0x280906, 10),
        (1349, 1349, 0x180506, 10),
        (1350, 1365, 0x030303, 11),
        (1366, 1366, 0x030303, 10),
        (1367, 1367, 0x030303, 9),
        (1368, 1368, 0x030303, 8),
        (1369, 1369, 0x030303, 7),
        (1370, 1370, 0x030303, 6),
        (1371, 1371, 0x030303, 5),
        (1372, 1372, 0x030303, 4),
        (1373, 1373, 0x030303, 3),
        (1374, 1374, 0x030303, 2),
        (1375, 1375, 0x030303, 1),
        (1376, 1376, 0x030303, 0),
        (1377, 1377, 0x070707, 0),
        (1378, 1378, 0x131313, 0),
        (1379, 1379, 0x2B2B2B, 0),
        (1380, 1380, 0x373737, 0),
        (1381, 1381, 0x434343, 0),
        (1382, 1382, 0x4F4F4F, 0),
        (1383, 1383, 0x5B5B5B, 0),
        (1384, 1384, 0x676767, 0),
        (1385, 1385, 0x737373, 0),
        (1386, 1386, 0x7F7F7F, 0),
        (1387, 1387, 0x818081, 0),
        (1388, 1388, 0x828182, 0),
        (1389, 1389, 0x838283, 0),
    ],
    5: [
        (1524, 1524, 0x75787C, 0),
        (1525, 1525, 0x6D7074, 0),
        (1526, 1526, 0x65686C, 0),
        (1527, 1527, 0x5D6064, 0),
        (1528, 1528, 0x55585C, 0),
        (1529, 1529, 0x4D5054, 0),
        (1530, 1530, 0x45484C, 0),
        (1531, 1531, 0x3D4044, 0),
        (1532, 1532, 0x35383C, 0),
        (1533, 1533, 0x2D3034, 0),
        (1534, 1706, 0x25282C, 0),
        (1707, 1707, 0x2D3034, 0),
        (1708, 1708, 0x35383C, 0),
        (1709, 1709, 0x3D4044, 0),
        (1710, 1710, 0x45484C, 0),
        (1711, 1711, 0x4D5054, 0),
        (1712, 1712, 0x55585C, 0),
        (1713, 1713, 0x5D6064, 0),
        (1714, 1714, 0x65686C, 0),
        (1715, 1715, 0x6D7074, 0),
        (1716, 1716, 0x75787C, 0),
    ],
    7: [
        (1206, 1225, 0x848284, 1),
        (1226, 1250, 0x848284, 2),
        (1251, 1275, 0x848284, 3),
        (1276, 1300, 0x848284, 4),
        (1301, 1325, 0x848284, 6),
        (1326, 1350, 0x848284, 7),
        (1351, 1375, 0x848284, 8),
        (1376, 1524, 0x848284, 9),
        (1525, 1549, 0x848284, 8),
        (1550, 1574, 0x848284, 7),
        (1575, 1599, 0x848284, 6),
        (1600, 1624, 0x848284, 4),
        (1625, 1649, 0x848284, 3),
        (1650, 1674, 0x848284, 2),
        (1675, 1749, 0x848284, 1),
    ],
}

# The eye depth nfs2sea.exe draws the earth and the strips of the horizon at, but on TR00 (Hrz_DrawHorizon 0x42daf0:
# oow 0.01, else 0.99999 as the sky's gradient: unfogged), metres: fogged as a wall this far
NFS2_HORIZON_BAND_DEPTH = 100


def nfs2_track_number(file_name: str) -> Optional[int]:
    """The number of a track file `TR<nn>.TRK` (the game's track index: its fog and sky; `TR<nn>` after a `_` too: a
    copy's name such as `NFS2_TR02_CUT`), None for another name"""
    match = re.search(r'(?i)(?:^|_)tr(\d\d)', file_name)
    return int(match.group(1)) if match else None


def _rgb(color: int) -> List[int]:
    return [(color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF]


def nfs2_track_fog(track: Optional[int]) -> dict:
    """The fog of "track_shading.json" for the track number `track`: `color` (RGB 0..255), `densities` (per metre of
    eye depth, by table: Glide's EXP table fog, 1 - exp(-density x w), w the eye depth in metres), `zones` ([first
    slice, last slice, colour, table] of the camera's slice, else the track's colour and table 0), `band_depth` (the
    horizon's earth and strips, 0: not fogged)"""
    color, d0, d1 = NFS2_TRACK_FOG.get(track, NFS2_DEFAULT_TRACK_FOG)
    step = (d1 - d0) * 0.05
    return {
        'color': _rgb(color),
        'densities': [round(d0 + i * step, 6) for i in range(NFS2_FOG_TABLES)],
        'zones': [[a, b, _rgb(c), t] for a, b, c, t in NFS2_FOG_ZONES.get(track, [])],
        'band_depth': 0 if track == 0 else NFS2_HORIZON_BAND_DEPTH,
    }


def nfs2_animated_material(texture: str, frames: int, delay: int) -> str:
    """The material of an animated texture map record: "<first frame>@a<frames>x<sim ticks per frame>" (the frames: the
    QFS images after the first one)"""
    return f'{texture}@a{frames}x{delay}'


def nfs2_texture_kind(resource_id: str, bitmap=None) -> Optional[str]:
    """How nfs2sea.exe draws a QFS image: 'translucent' a 32-bit one (its alpha blended, SRC_ALPHA / ONE_MINUS_SRC_ALPHA
    as every polygon, 0x497318; its own colour key at the load, FUN_00435850), 'keyed' a 16-bit 0565 one with texels of
    the colour key 0x7c0 (`bitmap`: its pixels as read, RGBA8888, the key transparent: FUN_00435700; bilinear edges of
    partial alpha the viewer blends over what is behind them), None an opaque one"""
    if '32Bit' in resource_id:
        return 'translucent'
    if '0565' in resource_id and bitmap is not None and any((v & 0xFF) == 0 for v in bitmap):
        return 'keyed'
    return None
