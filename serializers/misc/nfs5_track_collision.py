"""The track collision world of an NFS5 (Porsche Unleashed) track, as Porsche.exe builds it when a race loads (nfs-web
`decomp/nfs5/Porsche.exe.gzf`; C port of the same functions in nfs-web `src/nfs5/nfs5-physics/src/world_build.c`,
the reference this module is checked against: `decomp/nfs5/port-work/ammo-collision`).

The world (0x4876e0, 0x488090) holds three kinds of elements in a quadtree over x / z:
- faces (`WTreeElem_Quad` / `_Tri`, 0x4853c0 / 0x485c50): the primitives of the `pr` parts of the collidable
  articles' first level of detail, pointing at the article's `vt` vertices as stored (no `rt` transformation: an
  instance's faces stay at its template's vertices), each with the surface word of its material (the first u32 of the
  `tm` data, low 16 bits): `& 0xf` the surface type, 0 = not drivable (the face search skips it). Parts whose material
  has only bits 4..7 set (`flags & 0xffffff0f == 0`) are left out. A quad of a material with flags that is not flat
  (its fourth corner more than 0.04 off the plane of the others, 0x48a0a0) is split into two triangles;
- walls (`WTreeElem_Edge`, 0x485100): the records of `<track>.edg` ([Nfs5WallEdges](#nfs5walledges)), an edge
  longer than 100 in x or z turned into a 1 m stub;
- objects (`WTreeElem_CylinderObject` 0x486690, `WTreeElem_BoxObject` 0x486c20): the articles whose object tag
  (`animdefs.txt`) is `kCylinder` (radius 0.25 at the centre of the article's box) or `kBox` (the smallest
  rectangle around its `vt` vertices in x / z, turned in 0.1 degree steps, 0x474cb0), through the instance's
  transformation; collision type 2 solid, 3 driven through (`drivethru`), knocked over once (the instance and scene
  bundles' objects whose knock animation starts, 0x476380) or never hit (a looping animation runs from the start).

The articles go to bundles in this order (0x4879d0), each taking its articles out of the list: scene (the start
scene's GEOM_ELEMENTs, instances of the articles with an `rt` part 0 and Base flags 0x8000), instance (every other
article with an `rt` part 0), anim (an `Anqt` part), mid-ground (Base flags & 0x6000) and static (the rest); the
scene, instance and static bundles collide (articles with Base flags 0x40 not). Collision in the game is two
dimensional: a wall or an object stops a car at any height.

The module walks the decompressed CRP's bytes itself (`_Chunks`, the `.edg` records) instead of the parsed
`CrpGeometry` / `Nfs5WallEdges` data: it is a function by function port of the executable's loader, in single
precision, kept comparable with the C port line by line. It reads the files on disk (unsaved changes of the GUI are
not in it). The walls come from `<track>.edg` only: the game's fallback for a missing file, the edges computed from
every face (0x488590, pass 0 of 0x4750b0), is not ported (every track of the game has the file), so a world built
without the file has no walls (`Nfs5CollisionWorld.has_edges_file`).
"""

import math
import re
import struct
from typing import Dict, List, Optional, Tuple

import numpy as np

F = np.float32

FOURCC_VT = 0x76742020
FOURCC_FD = 0x64662020
FOURCC_BASE = 0x42617365
FOURCC_PR = 0x70722020
FOURCC_ARTI = 0x41727469
FOURCC_MT = 0x6D742020
FOURCC_RT = 0x74720000
FOURCC_ANQT = 0x416E7174
FOURCC_ANIM = 0x416E696D
# the FourCC of a primitive part's info row by its type number (0x5e5084)
_ROW_FOURCC = [0x76742020, 0x6E6D2020, 0x75762020, 0x64662020, 0x42617365, 0x70722020, 0x65662020]


def _row_fourcc(row_type: int) -> Optional[int]:
    """The FourCC of an info row's type: a number of the table, from 0x100 on the two characters themselves; None for
    the numbers past the table (the exe reads what follows it)"""
    if row_type < len(_ROW_FOURCC):
        return _ROW_FOURCC[row_type]
    return (row_type << 16 | 0x2020) if row_type >= 0x100 else None


# by primitive type (1 strip, 2 lines, 3 triangles, 4 quads): indices per primitive (0x5e5138), the step between
# primitives (0x5e514c), log2 of the step or -1 (divide by 3, 0x5e5160)
_PRIM_VERTS = [0, 3, 2, 3, 4]
_PRIM_STEP = [0, 1, 2, 3, 4]
_PRIM_SHIFT = [0, 0, 1, -1, 2]

# object collide types of animdefs.txt
COLLIDE_CYLINDER = 1
COLLIDE_BOX = 2
COLLIDE_SMACKABLE = 3

# what an object does to a car (the element's collision type 0x487290 over the race)
OBJECT_NONE = 0  # its animation runs from the start: never hit
OBJECT_KNOCKED = 1  # the first hit knocks it over (no push), passed through for the rest of the race
OBJECT_SOLID = 2
OBJECT_DRIVE_THROUGH = 3  # a crash sound above 2 m/s, no push


def _u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def _s32(b, o):
    return struct.unpack_from('<i', b, o)[0]


def _u16(b, o):
    return struct.unpack_from('<H', b, o)[0]


def _s16(b, o):
    return struct.unpack_from('<h', b, o)[0]


def _f32(b, o):
    return F(struct.unpack_from('<f', b, o)[0])


class _Chunks:
    """The EAGL chunk tree of a decompressed CRP: 16-byte chunks {id, info, count, offset}; a container's children at
    offset x 16, a part's data at offset bytes, relative to the chunk when info bit 2 (0x59f4d0..0x59f8f0)"""

    def __init__(self, data: bytes):
        self.d = data

    def id(self, c):
        return _u32(self.d, c)

    def info(self, c):
        return _u32(self.d, c + 4)

    def count(self, c):
        return _u32(self.d, c + 8)

    def norm_id(self, c):
        i = self.id(c)
        return ((i & 0xFFFF2020) | 0x2020) if self.info(c) & 1 else i

    def index(self, c):
        return (self.id(c) & 0xFFFF) if self.info(c) & 1 else 0xFFFFFFFF

    def children(self, c):
        off = _u32(self.d, c + 12)
        return c + off * 16 if self.info(c) & 2 else off

    def data(self, c):
        off = _u32(self.d, c + 12)
        return c + off if self.info(c) & 2 else off

    def end(self, c):
        return self.children(c) + ((self.info(c) >> 5) + self.count(c)) * 16

    def _lower_bound(self, pos, n, id_):
        lo, length = 0, n
        while length:
            half = length >> 1
            if self.id(pos + (lo + half) * 16) < id_:
                lo += half + 1
                length -= half + 1
            else:
                length = half
        pos += lo * 16
        return pos, (self.id(pos) if lo < n else 0)

    def find(self, c, id_):
        """0x59f7c0: the child with exactly this id (among the parts after the leading children), else the end"""
        info = self.info(c)
        p = self.children(c) + (info >> 5) * 16
        end = p + self.count(c) * 16
        if info & 8:
            p, found = self._lower_bound(p, self.count(c), id_)
            return p if found == id_ else end
        while p < end and self.id(p) != id_:
            p += 16
        return p

    def find_range(self, c, type_, first, max_):
        """0x59f700: the first child of type `type_` with an index in [first, max_], else the end"""
        info = self.info(c)
        p = self.children(c) + (info >> 5) * 16
        end = p + self.count(c) * 16
        if first == 0xFFFFFFFF:
            p, found = self._lower_bound(p, self.count(c), type_)
            return p if found == type_ else end
        p, found = self._lower_bound(p, self.count(c), (type_ & 0xFFFF0000) | first)
        if ((found & 0xFFFF2020) | 0x2020) != type_ or max_ < (found & 0xFFFF):
            return end
        return p

    def leading(self, c, type_):
        """The leading children (info >> 5 of them) of the normalised type: 0x59f4d0 counts them from the first one,
        0x59f530 finds the first"""
        p = self.children(c)
        n = self.info(c) >> 5
        first, found = self._lower_bound(p, n, type_)
        count = sum(1 for k in range(n) if self.norm_id(p + k * 16) == type_)
        if found != type_:
            return []
        return [first + k * 16 for k in range(count)]

    def next_part(self, article, it, type_, end_index):
        """0x4510f0: the next child while of `type_` with an index below `end_index`, else the article's end"""
        last = self.end(article)
        it += 16
        if it != last and self.norm_id(it) == type_ and self.index(it) < end_index:
            return it
        return last


# ---------------------------------------------------------------------------------------------------------------
# animdefs.txt (0x47eba0, the ANIM section parser 0x47dcf0, its value readers, the lookup 0x47ed90)


def _kept(c: str) -> bool:
    return c.isascii() and (c.isalnum() or c in ';{}=:')


def _atof(s: str, p: int) -> float:
    """MSVC atof of the filtered text at p (digits, letters; no '.' or '-' are left in it)"""
    j = p
    while j < len(s) and s[j] == '+':
        j += 1
    k = j
    while k < len(s) and s[k].isdigit():
        k += 1
    if k == j:
        return 0.0
    if k + 1 < len(s) and s[k] == 'e' and s[k + 1].isdigit():
        k += 1
        while k < len(s) and s[k].isdigit():
            k += 1
    return float(s[j:k])


def _atoi(s: str, p: int) -> int:
    k = p
    while k < len(s) and s[k].isdigit():
        k += 1
    return int(s[p:k]) if k > p else 0


def _tag(s: str) -> int:
    b = [ord(c.upper()) & 0xFF for c in s[:4]] + [0] * 4
    return b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24


class ObjectDefinition:
    def __init__(self):
        self.tag = 0
        self.collide_type = 0
        self.radius = 0.5
        self.drivethru = False
        self.triggerable = False
        # pieces: (base group tag, quat group tag)
        self.pieces: List[Tuple[int, int]] = []
        self.speeds: List[float] = []
        self.speed_pieces = [0, 0, 0, 0]


def parse_animdefs(text: bytes) -> List[ObjectDefinition]:
    """The object definitions of animdefs.txt as Porsche.exe reads them: the text lowercased, only letters, digits and
    `; { } = :` kept, `//` comments dropped; each `section:anim{...}` a definition (keys prefix-matched in the exe's
    order), other sections skipped by brace matching"""
    raw = text.decode('latin-1')
    out = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if _kept(c):
            out.append(c.lower())
        if c == '/' and i + 1 < len(raw) and raw[i + 1] == '/':
            ch = '/'
            while True:
                if ch == '\r':
                    break
                if i + 1 >= len(raw):
                    break
                ch = raw[i + 1]
                i += 1
                if ch == '\n':
                    break
        i += 1
    f = ''.join(out)
    n = len(f)
    at = lambda p: f[p] if p < n else '\0'
    defs: List[ObjectDefinition] = []

    def skip_section(p):
        depth = 1
        while _kept(at(p)) and at(p) != '{':
            p += 1
        p += 1
        while True:
            ch = at(p)
            if not _kept(ch) or depth == 0:
                return p
            if ch == '{':
                depth += 1
            if ch == '}':
                depth -= 1
            p += 1

    def value(p, key):
        """(the value's position, the position past its ';') or None"""
        if not f.startswith(key, p):
            return None
        v = p + len(key)
        if at(v) == '=':
            v += 1
        semi = f.find(';', p)
        if semi < 0:
            return None
        return v, semi + 1

    def parse_piece(p):
        """0x47e7c0: (the position after the piece, its base and quat group tags) or (None, None)"""
        if not f.startswith('section:piece{', p):
            return None, None
        p += len('section:piece{')
        base = quat = 0
        while at(p) != '}' and p < n:
            done = False
            for k, key in enumerate(('basegroup', 'quatgroup', 'vertgroup', 'playbackrate', 'properties')):
                if not f.startswith(key, p):
                    continue
                v = p + len(key)
                if at(v) == '=':
                    v += 1
                semi = f.find(';', p)
                if semi < 0:
                    continue
                p = semi + 1
                done = True
                if k == 0:
                    base = _tag(f[v : f.find(';', v)])
                elif k == 1:
                    quat = _tag(f[v : f.find(';', v)])
                break
            if not done:
                semi = f.find(';', p)
                if semi < 0:
                    break
                p = semi + 1
        return p + 1, (base, quat)

    def parse_anim(p):
        p += len('section:anim{')
        d = ObjectDefinition()
        while at(p) != '}' and p < n:
            if f.startswith('section:piece', p):
                if len(d.speeds) < 5:
                    d.speed_pieces[max(len(d.speeds), 1) - 1] += 1
                after, piece = parse_piece(p)
                d.pieces.append(piece or (0, 0))
                if after is None:
                    # not "section:piece{": the exe reads from NULL here. The definitions end with this one
                    defs.append(d)
                    return n
                p = after
                continue
            which = (
                0
                if f.startswith('tag', p)
                else 1
                if f.startswith('collidetype', p)
                else 2
                if f.startswith('audiotype', p)
                else -1
            )
            if which >= 0:
                v = p + (3, 11, 9)[which]
                if at(v) == '=':
                    v += 1
                semi = f.find(';', p)
                if semi >= 0:
                    p = semi + 1
                    buf = f[v : f.find(';', v)][:255]
                    if which == 0:
                        d.tag = _tag(buf)
                    elif which == 1:
                        if buf.startswith('ksmackable'):
                            d.collide_type = COLLIDE_SMACKABLE
                        elif buf.startswith('kcylinder'):
                            d.collide_type = COLLIDE_CYLINDER
                        elif buf.startswith('kbox'):
                            d.collide_type = COLLIDE_BOX
                    continue
            if f.startswith('speed', p) and f.find(';', p) >= 0:
                v = p + 5
                if at(v) == '=':
                    v += 1
                d.speeds.append(_atof(f, v))
                p = f.find(';', p) + 1
                continue
            handled = False
            for key in ('mass', 'velocityfactor', 'frametickoffset', 'ticksperverframe', 'radius', 'triggerable'):
                r = value(p, key)
                if r:
                    v, p = r
                    if key == 'radius':
                        d.radius = _atof(f, v)
                    elif key == 'triggerable':
                        d.triggerable = _atoi(f, v) != 0
                    handled = True
                    break
            if handled:
                continue
            r = value(p, 'drivethru') or value(p, 'drivethrough')
            if r:
                v, p = r
                d.drivethru = _atoi(f, v) != 0
                continue
            r = value(p, 'dynamiclight')
            if r:
                p = r[1]
                continue
            semi = f.find(';', p)
            if semi >= 0:
                p = semi + 1
                continue
            brace = f.find('}', p)
            if brace >= 0:
                p = brace + 1
                continue
            break
        defs.append(d)
        return p + 1

    p = 0
    while p < n:
        if f.startswith('section:anim', p):
            if not f.startswith('section:anim{', p):
                p = skip_section(p)
                continue
            p = parse_anim(p)
        else:
            p = skip_section(p)
    return defs


def find_definition(defs: List[ObjectDefinition], tag: int) -> Optional[ObjectDefinition]:
    """0x47ed90: the definition with this tag; an unknown tag gets the first definition; tag 0: none"""
    if tag == 0 or not defs:
        return None
    for d in defs:
        if d.tag == tag:
            return d
    return defs[0]


# ---------------------------------------------------------------------------------------------------------------
# the scene files (0x46ccb0, 0x46d600, the parser 0x46c220): only their GEOM_ELEMENTs collide


class _ScnStream:
    """A text file as MSVC's fopen(.., "r") reads it ("\\r\\n" as "\\n"), read by fscanf %s / %d / %f and fgets"""

    def __init__(self, data: bytes):
        self.d = data
        self.p = 0

    def _skip_ws(self):
        while self.p < len(self.d) and chr(self.d[self.p]).isspace():
            self.p += 1

    def _word(self):
        self._skip_ws()
        q = self.p
        while q < len(self.d) and not chr(self.d[q]).isspace():
            q += 1
        return self.d[self.p : q].decode('latin-1')

    def token(self):
        self._skip_ws()
        if self.p >= len(self.d):
            return None
        w = self._word()
        self.p += len(w)
        return w

    def number(self, is_float):
        w = self._word()
        m = re.match(r'[+-]?(\d+\.?\d*([eE][+-]?\d+)?|\.\d+([eE][+-]?\d+)?)' if is_float else r'[+-]?\d+', w)
        if not m:
            return None
        self.p += m.end()
        return F(float(m.group(0))) if is_float else int(m.group(0))

    def line(self):
        n = 0
        while n < 0x3F and self.p < len(self.d):
            c = self.d[self.p]
            if c == 0x0D and self.p + 1 < len(self.d) and self.d[self.p + 1] == 0x0A:
                self.p += 1
                c = 0x0A
            self.p += 1
            n += 1
            if c == 0x0A:
                break


def _read_geom(f: _ScnStream):
    """0x46a0d0 + 0x46a2b0 (CGeomElem): the version, then for 1..5 the position, the rotation (3x3 rows), ints (the tag
    the first of 6 in versions 1, 2, else the second), version 4 a scale percent in the eighth int's low 16 bits,
    version 5 a scale (%f x3); versions 2.. two fgets. Returns (position, rotation, tag, scale)"""
    pos = [F(0), F(0), F(0)]
    rot = [F(1), F(0), F(0), F(0), F(1), F(0), F(0), F(0), F(1)]
    tag = -1
    scale = [F(100), F(100), F(100)]
    version = f.number(False)
    version = 0 if version is None else version

    def floats(target, k):
        for i in range(k):
            v = f.number(True)
            if v is None:
                return False
            target[i] = v
        return True

    if 1 <= version <= 5:
        floats(pos, 3)
        floats(rot, 9)
        count = 6 if version <= 2 else (8 if version == 4 else 7)
        ints = []
        ok = True
        for _ in range(count):
            v = f.number(False)
            if v is None:
                ok = False
                break
            ints.append(v)
        tag_index = 0 if version <= 2 else 1
        if len(ints) > tag_index:
            tag = ints[tag_index]
        if ok and version == 4:
            s = ints[7] & 0xFFFF
            s = s - 0x10000 if s & 0x8000 else s
            scale = [F(s)] * 3
        elif ok and version == 5:
            floats(scale, 3)
        if version >= 2:
            f.line()
            f.line()
    return pos, rot, tag, scale


def parse_scene_geoms(track: str, scn_files: List[Tuple[str, bytes]], reverse: bool = False):
    """The GEOM_ELEMENTs of a race's scene files, in the game's order (0x46ccb0, 0x46d600): every `*.scn` whose name
    starts with the track's (ignoring case) and whose rest starts with none of _FSTART, _BSTART, _ST, in the folder's
    order, then `<track>_FStart.scn` (`_BStart.scn` in a reversed race)"""
    geoms = []

    def parse(data):
        f = _ScnStream(data)
        while True:
            w = f.token()
            if w is None:
                break
            if w == 'GEOM_ELEMENT':
                geoms.append(_read_geom(f))
            elif w == 'TRIGGER_ELEMENT':
                # its fields are numbers and two lines the word loop passes over
                pass

    t = track.upper()
    start = None
    for name, data in sorted(scn_files, key=lambda x: x[0].upper()):
        u = name.upper()
        if not u.endswith('.SCN') or not u.startswith(t):
            continue
        rest = u[len(t) :]
        if rest == ('_BSTART.SCN' if reverse else '_FSTART.SCN'):
            start = data
        if rest.startswith('_FSTART') or rest.startswith('_BSTART') or rest.startswith('_ST'):
            continue
        parse(data)
    if start is not None:
        parse(start)
    return geoms


# ---------------------------------------------------------------------------------------------------------------
# geometry helpers in single precision (the game's x87 runs at 24 bits)

_ID3 = [F(1), F(0), F(0), F(0), F(1), F(0), F(0), F(0), F(1)]


def _transform(rot, pos, p):
    """Row vector p (x, y, z) through the 4x4 rows (r0 r1 r2 0) (r3 r4 r5 0) (r6 r7 r8 0) (pos 1) (0x539f50)"""
    x, y, z = p
    return (
        F(F(F(x * rot[0]) + F(y * rot[3])) + F(z * rot[6])) + pos[0],
        F(F(F(z * rot[7]) + F(rot[1] * x)) + F(y * rot[4])) + pos[1],
        F(F(F(pos[2] + F(rot[2] * x)) + F(z * rot[8]))) + F(y * rot[5]),
    )


def _face_normal(p0, p1, p2):
    """0x489f90: (p1 - p0) x (p0 - p2), normalised, y at most 0.9999 (a tiny one: y 0.9999, x and z unscaled)"""
    a = [F(p1[i] - p0[i]) for i in range(3)]
    b = [F(p0[i] - p2[i]) for i in range(3)]
    n = [F(F(a[1] * b[2]) - F(a[2] * b[1])), F(F(a[2] * b[0]) - F(a[0] * b[2])), F(F(a[0] * b[1]) - F(a[1] * b[0]))]
    length = F(math.sqrt(float(F(F(F(n[0] * n[0]) + F(n[1] * n[1])) + F(n[2] * n[2])))))
    y_max = np.frombuffer(struct.pack('<I', 0x3F7FF972), dtype=np.float32)[0]
    if not (float(length) >= 0.01):
        n[1] = y_max
        return n
    inv = F(F(1) / length)
    n = [F(n[0] * inv), F(inv * n[1]), F(n[2] * inv)]
    if n[1] >= y_max:
        n[1] = y_max
    return n


def _quad_flatness(v):
    """0x48a0a0: how far the fourth corner is off the plane of the first three (in y)"""
    n = _face_normal(v[0], v[1], v[2])
    d = F(F(F(v[0][2] * n[2]) + F(v[0][1] * n[1])) + F(v[0][0] * n[0]))
    t = -F(F(-d + F(v[3][2] * n[2])) + F(v[3][0] * n[0]))
    with np.errstate(all='ignore'):
        t = F(v[3][1] - F(t / n[1]))
    if not (t > 0):
        t = -t
    return t


def _lt_u(a, b):
    return not (a >= b)


def _hull_xz(points):
    """0x5a0480: the x / z convex hull of the points, built point by point (literal port, its start rule included)"""
    # 1e-8
    eps = np.frombuffer(struct.pack('<I', 0x322BCC77), dtype=np.float32)[0]
    out = [points[0]]
    k = 1
    h = 1
    n = len(points)
    while k < n and h == 1:
        p = points[k]
        dx, dz = F(p[0] - out[0][0]), F(p[2] - out[0][2])
        if F(F(dz * dz) + F(dx * dx)) > eps:
            out.append(p)
            h = 2
        k += 1
    while k < n:
        p = points[k]
        k += 1
        seen = []
        neg = 0
        for i in range(h):
            a, b = out[i], out[(i + 1) % h if i + 1 < h else 0]
            ex, ez = F(b[0] - a[0]), F(b[2] - a[2])
            qx, qz = F(p[0] - a[0]), F(p[2] - a[2])
            s = not _lt_u(F(F(qx * ez) - F(qz * ex)), F(0))
            seen.append(s)
            if not s:
                neg += 1
        if not neg:
            continue
        if seen[0]:
            s = 1
            while seen[s]:
                s += 1
        elif seen[h - 1]:
            s = 0
        else:
            s = h - 1
            while True:
                fl = seen[s - 1]
                s -= 1
                if fl:
                    break
            s += 1
        keep = h - neg + 1
        tmp = [p]
        i, j = 0, s + neg
        while i < keep:
            if j >= h:
                j -= h
            tmp.append(out[j])
            i += 1
            j += 1
        nh = keep + 1
        new = [tmp[0]]
        i = 1
        while len(new) < nh:
            dx, dz = F(tmp[i - 1][0] - tmp[i][0]), F(tmp[i - 1][2] - tmp[i][2])
            if F(F(dz * dz) + F(dx * dx)) > eps:
                new.append(tmp[i])
            else:
                nh -= 1
            i += 1
        out = new
        h = nh
    return out


def _footprint(vertices):
    """0x474cb0: the smallest rectangle around the x / z hull of the vertices, over the turns 0, 0.1 .. < 90 degrees
    (the first strictly smaller area), centred on the hull point with the farthest other hull point; its corners
    (min x, min z) (min x, max z) (max x, max z) (max x, min z), turned back and moved to that point"""
    hull = _hull_xz(vertices)
    n = len(hull)
    best, far = F(0), 0
    for k in range(n):
        for j in range(n):
            dz, dx = F(hull[k][2] - hull[j][2]), F(hull[k][0] - hull[j][0])
            d = F(F(dx * dx) + F(dz * dz))
            if d > best:
                best, far = d, k
    cx = F(F(hull[far][0] + hull[far][0]) * F(0.5))
    cz = F(F(hull[far][2] + hull[far][2]) * F(0.5))
    hx = np.array([F(h[0] - cx) for h in hull], dtype=np.float32)
    hz = np.array([F(h[2] - cz) for h in hull], dtype=np.float32)
    deg = np.frombuffer(struct.pack('<I', 0x3B360B61), dtype=np.float32)[0]
    best_area, best_angle = F(1e10), F(0)
    bmin, bmax = (F(0), F(0)), (F(0), F(0))
    angle = F(0)
    while _lt_u(angle, F(90)):
        t = F(angle * deg)
        turns = F(t - F(math.trunc(float(t))))
        s, c = F(math.sin(float(turns) * 2 * math.pi)), F(math.cos(float(turns) * 2 * math.pi))
        # rotation about y: rows (c 0 -s) (0 1 0) (s 0 c)
        rx = (hx * c + hz * s).astype(np.float32)
        rz = (hx * -s + hz * c).astype(np.float32)
        mn, mx = (rx.min(), rz.min()), (rx.max(), rz.max())
        area = F(F(mx[1] - mn[1]) * F(mx[0] - mn[0]))
        if _lt_u(area, best_area):
            best_angle, bmin, bmax, best_area = angle, mn, mx, area
        angle = F(angle + F(0.1))
    t = F(-best_angle * deg)
    turns = F(t - F(math.trunc(float(t))))
    s, c = F(math.sin(float(turns) * 2 * math.pi)), F(math.cos(float(turns) * 2 * math.pi))
    corners = [(bmin[0], bmin[1]), (bmin[0], bmax[1]), (bmax[0], bmax[1]), (bmax[0], bmin[1])]
    return [(F(cx + F(F(x * c) + F(z * s))), F(0), F(cz + F(F(x * -s) + F(z * c)))) for x, z in corners]


# ---------------------------------------------------------------------------------------------------------------
# the world


class Nfs5CollisionWorld:
    def __init__(self):
        # (corners [(x, y, z) x 3 or 4] in game axes, surface word)
        self.faces: List[Tuple[list, int]] = []
        # (p0, p1, flags)
        self.edges: List[Tuple[tuple, tuple, int]] = []
        # ('cylinder', centre (x, y, z), radius, min y, max y, kind, article) / ('box', corners [(x, z) x 4], centre
        # (x, z), radius, min y, max y, kind, article); article: the index of the object's article in the CRP (a scene
        # object's: its template's)
        self.objects: List[tuple] = []
        # the scene bundle's instances (the GEOM_ELEMENTs of the race's scene files, 0x46d1d0), drawn and collided by
        # the game at these places: (template's article index, tag, rotation 3x3 rows with the scale, position)
        self.scene_instances: List[Tuple[int, int, list, list]] = []
        # False: built without `<track>.edg`, so without walls (`edges` empty)
        self.has_edges_file = True


class _Bundle:
    def __init__(self, transformed):
        self.transformed = transformed
        self.articles = []
        # per article: (rotation 3x3 rows, position, tag)
        self.instances = []
        # (article, tag)
        self.templates = []

    def template_index(self, tag):
        for i, (_, t) in enumerate(self.templates):
            if t == tag:
                return i
        return -1


def build_collision_world(
    crp: bytes,
    edg: Optional[bytes],
    animdefs: bytes,
    track: str,
    scn_files: List[Tuple[str, bytes]],
    reverse: bool = False,
) -> Nfs5CollisionWorld:
    """Porsche.exe's collision world of a track (0x4876e0 / 0x488090): `crp` the decompressed CRP, `edg` the
    `<track>.edg` file, `animdefs` the track folder's `animdefs.txt`, `scn_files` (name, bytes) the folder's `*.scn`"""
    ch = _Chunks(crp)
    root = 0
    if ch.id(root) != 0x5472616B:
        raise ValueError('not an NFS5 track CRP')
    world = Nfs5CollisionWorld()
    defs = parse_animdefs(animdefs)

    # materials (0x44a770): the surface flags by 'mt' index
    materials: Dict[int, int] = {}
    end = ch.end(root)
    p = ch.find_range(root, FOURCC_MT, 0, 0xFFFFFFFF)
    while p != end and ch.norm_id(p) == FOURCC_MT:
        materials[ch.index(p)] = _u32(crp, ch.data(p))
        p += 16

    def base_of(a):
        e = ch.find(a, FOURCC_BASE)
        return ch.data(e)

    def part(a, id_):
        e = ch.find(a, id_)
        return None if e == ch.end(a) else e

    articles = ch.leading(root, FOURCC_ARTI)
    article_indexes = {a: i for i, a in enumerate(articles)}
    left = list(articles)
    geoms = parse_scene_geoms(track, scn_files, reverse)

    # the scene bundle (0x482840 / 0x482970, its instances 0x46d1d0): templates = 'rt' articles with Base flags 0x8000
    scene = _Bundle(True)
    for a in left:
        if part(a, FOURCC_RT) is None:
            continue
        b = base_of(a)
        if _u32(crp, b) & 0x8000:
            scene.templates.append((a, _s32(crp, b + 0x44)))
    count = min(len(geoms), 0x40)
    scene_collides = len(geoms) > 0
    if scene.templates:
        for pos, rot, tag, scale in geoms[:count]:
            k = scene.template_index(tag)
            if k < 0:
                k = 0
            s = [F(x * F(0.01)) for x in scale]
            r = [F(rot[i * 3 + j] * s[j]) for i in range(3) for j in range(3)]
            a, t = scene.templates[k]
            scene.articles.append(a)
            scene.instances.append([r, list(pos), t])
        # triggerable instances moved out of the way (0x483070)
        for inst in scene.instances:
            d = find_definition(defs, inst[2])
            if d and d.triggerable:
                if inst[1][1] > 8000:
                    inst[1][1] = F(inst[1][1] - F(10000))
                if not (inst[1][1] > 8000):
                    inst[1][1] = F(inst[1][1] + F(10000))
        world.scene_instances = [
            (article_indexes[a], inst[2], list(inst[0]), list(inst[1]))
            for a, inst in zip(scene.articles, scene.instances)
        ]

    # the instance bundle (0x4781a0): every article with an 'rt' part 0; Base flags 0x8000 are templates
    instance = _Bundle(True)
    for i, a in enumerate(left):
        if a is None:
            continue
        rt = part(a, FOURCC_RT)
        if rt is None:
            continue
        b = base_of(a)
        tag = _s32(crp, b + 0x44)
        if _u32(crp, b) & 0x8000:
            instance.templates.append((a, tag))
        else:
            m = ch.data(rt)
            rot = [_f32(crp, m + k * 4) for k in (0, 1, 2, 4, 5, 6, 8, 9, 10)]
            pos = [_f32(crp, m + 0x30), _f32(crp, m + 0x34), _f32(crp, m + 0x38)]
            anim = part(a, FOURCC_ANIM)
            if anim is not None and _s32(crp, ch.data(anim)) != 0:
                rot, pos = list(_ID3), [F(0), F(0), F(0)]
            instance.articles.append(a)
            instance.instances.append([rot, pos, tag])
        left[i] = None
    # anim (an 'Anqt' part), mid-ground (Base flags & 0x6000): no collision; static: the rest
    for i, a in enumerate(left):
        if a is not None and part(a, FOURCC_ANQT) is not None:
            left[i] = None
    for i, a in enumerate(left):
        if a is not None and _u32(crp, base_of(a)) & 0x6000:
            left[i] = None
    static = _Bundle(False)
    static.articles = [a for a in left if a is not None]
    static.instances = [None] * len(static.articles)

    def knock_starts(bundle, d):
        """0x476380 at speed 0: the first piece's quat group template has an 'Anim' chunk whose first two u32 are not
        both 0 (what decides whether the knock runs: the later pieces only add animations)"""
        if d is None or not d.pieces:
            return False
        quat = bundle.template_index(d.pieces[0][1])
        if quat < 0:
            return False
        anim = part(bundle.templates[quat][0], FOURCC_ANIM)
        if anim is None:
            return False
        q = ch.data(anim)
        return _s32(crp, q) != 0 or _s32(crp, q + 4) != 0

    def object_kind(bundle, index, d):
        """The element's collision type over the race (0x487290): static objects 2, or 3 with drivethru; instance and
        scene objects 0 while their animation runs (a looping one starts at load, 0x4772f0), else 1 when a hit starts
        the knock, 2 when none can"""
        if not bundle.transformed:
            return OBJECT_DRIVE_THROUGH if d.drivethru else OBJECT_SOLID
        article = bundle.articles[index]
        b = base_of(article)
        record_def = find_definition(defs, bundle.instances[index][2])
        if not (_u32(crp, b) & 0x40):
            own = find_definition(defs, _s32(crp, b + 0x44))
            t = bundle.template_index(bundle.instances[index][2])
            if own is not None and t >= 0 and own.collide_type != COLLIDE_SMACKABLE:
                anim = part(bundle.templates[t][0], FOURCC_ANIM)
                if anim is not None and _u32(crp, ch.data(anim) + 4) != 0 and knock_starts(bundle, record_def):
                    return OBJECT_NONE
        return OBJECT_KNOCKED if knock_starts(bundle, record_def) else OBJECT_SOLID

    def article_box(bundle, index):
        b = base_of(bundle.articles[index])
        mn = [_f32(crp, b + 0x14 + k * 4) for k in range(3)]
        mx = [_f32(crp, b + 0x20 + k * 4) for k in range(3)]
        corners = [
            (
                mx[0] if k in (1, 2, 5, 6) else mn[0],
                mx[1] if k in (2, 3, 6, 7) else mn[1],
                mx[2] if k >= 4 else mn[2],
            )
            for k in range(8)
        ]
        if bundle.transformed:
            rot, pos, _ = bundle.instances[index]
            corners = [_transform(rot, pos, c) for c in corners]
        lo = [min(c[k] for c in corners) for k in range(3)]
        hi = [max(c[k] for c in corners) for k in range(3)]
        return lo, hi

    def vt_vertices(article, vidx):
        e = part(article, (FOURCC_VT & 0xFFFF0000) | vidx)
        if e is None:
            return None, 0
        return ch.data(e), ch.count(e)

    def build(bundle):
        """0x4750b0 PCollideArticleBundle, pass 1 (the tree)"""
        zero = (F(0), F(0), F(0))
        vi = [0, 0, 0, 0]
        v = [zero, zero, zero, zero]
        for ai, article in enumerate(bundle.articles):
            b = base_of(article)
            ranges = b + _s32(crp, b + 4) * 12 + 0x64
            if crp[b] & 0x40:
                continue
            d = find_definition(defs, _s32(crp, b + 0x44))
            if d is not None and d.collide_type in (COLLIDE_CYLINDER, COLLIDE_BOX):
                lo, hi = article_box(bundle, ai)
                kind = object_kind(bundle, ai, d)
                if d.collide_type == COLLIDE_CYLINDER:
                    centre = tuple(F(F(lo[k] + hi[k]) * F(0.5)) for k in range(3))
                    world.objects.append(('cylinder', centre, F(0.25), lo[1], hi[1], kind, article_indexes[article]))
                else:
                    data, n = vt_vertices(article, _u16(crp, ranges + 8))
                    points = [
                        (_f32(crp, data + k * 16), _f32(crp, data + k * 16 + 4), _f32(crp, data + k * 16 + 8))
                        for k in range(n if data is not None else 0)
                    ]
                    fp = _footprint(points) if points else [(F(0), F(0), F(0))] * 4
                    if bundle.transformed:
                        rot, pos, _ = bundle.instances[ai]
                        fp = [_transform(rot, pos, c) for c in fp]
                    cx = F(F(lo[0] + hi[0]) * F(0.5))
                    cz = F(F(lo[2] + hi[2]) * F(0.5))
                    radius = F(F(math.hypot(float(F(hi[0] - cx)), float(F(hi[2] - cz)))) * F(1.05))
                    world.objects.append(
                        (
                            'box',
                            [(c[0], c[2]) for c in fp],
                            (cx, cz),
                            radius,
                            lo[1],
                            hi[1],
                            kind,
                            article_indexes[article],
                        )
                    )
                continue
            if crp[ranges] == 0:
                continue
            aend = ch.end(article)
            it = ch.find_range(article, FOURCC_PR, _u16(crp, ranges + 4), _u16(crp, ranges + 6))
            while it != aend:
                pr = ch.data(it)
                nidx = ch.count(it)
                ptype = _s16(crp, pr)
                mat = _s32(crp, pr + 4) & 0xFFFF
                flags = materials.get(mat, 0)
                data, _ = vt_vertices(article, _u16(crp, ranges + 8))
                # a primitive type the tables do not have, or no vertices: not a part of the game's files, left out
                if flags & 0xFFFFFF0F and 1 <= ptype < len(_PRIM_VERTS) and data is not None:
                    nv = _PRIM_VERTS[ptype]
                    rows = _s32(crp, pr + 0x28)
                    irows = _s32(crp, pr + 0x2C)
                    vt_row = None
                    for r in range(rows):
                        row = pr + 0x30 + r * 16
                        t = _u16(crp, row + 0xA)
                        if _row_fourcc(t) == FOURCC_VT:
                            vt_row = row
                            break
                    shift = _PRIM_SHIFT[ptype]
                    nprim = ((nidx - nv) >> shift) + 1 if shift >= 0 else (nidx - nv) // 3 + 1
                    step = _PRIM_STEP[ptype]
                    for k in range(nprim):
                        if vt_row is not None:
                            base_index = _s32(crp, vt_row + 4) >> 4
                            stream = _u16(crp, vt_row + 0xE)
                            if stream == 0xFFFF:
                                vi = [base_index + step * k + i for i in range(nv)] + vi[nv:]
                            else:
                                q = pr + _s32(crp, pr + 0x34 + (stream + rows * 2) * 8) + (irows + rows * 2 + 6) * 8
                                q += step * k
                                vi = [crp[q + i] + base_index for i in range(nv)] + vi[nv:]
                        for i in range(nv):
                            o = data + vi[i] * 16
                            v[i] = (_f32(crp, o), _f32(crp, o + 4), _f32(crp, o + 8))
                        # all three in one vertical line: nothing
                        if v[0][0] == v[1][0] == v[2][0] and v[0][2] == v[1][2] == v[2][2]:
                            continue
                        surface = flags & 0xFFFF
                        if nv == 4:
                            if flags == 0 or not (_quad_flatness(v) > 0.04):
                                world.faces.append((list(v), surface))
                            else:
                                world.faces.append(([v[0], v[1], v[2]], surface))
                                v[1] = v[0]
                                world.faces.append(([v[1], v[2], v[3]], surface))
                        else:
                            if v[0] == v[1] or v[0] == v[2] or v[1] == v[2]:
                                continue
                            world.faces.append(([v[0], v[1], v[2]], surface))
                it = ch.next_part(article, it, FOURCC_PR, _u16(crp, ranges + 6))

    if scene_collides:
        build(scene)
    build(instance)
    build(static)

    # the edges (0x487e80)
    world.has_edges_file = edg is not None
    if edg:
        n = (len(edg) - 4) // 28
        for i in range(n):
            o = 4 + i * 28
            p0 = [_f32(edg, o + 4), _f32(edg, o + 8), _f32(edg, o + 12)]
            p1 = [_f32(edg, o + 16), _f32(edg, o + 20), _f32(edg, o + 24)]
            if F(max(p0[0], p1[0]) - min(p0[0], p1[0])) > 100 or F(max(p0[2], p1[2]) - min(p0[2], p1[2])) > 100:
                p0 = list(p1)
                p1 = [F(p1[0] + F(1)), p1[1], p1[2]]
            world.edges.append((tuple(p0), tuple(p1), edg[o]))
    return world


# ---------------------------------------------------------------------------------------------------------------
# the export: one file per terrain chunk

NFS5_COLLISION_FORMAT_VERSION = 1


def _r(x) -> float:
    return round(float(x), 4)


def nfs5_chunk_collision_files(world: Nfs5CollisionWorld, chunk_positions: List[Tuple[float, float, float]]) -> list:
    """The world's elements split by terrain chunk (`chunk_positions` in game axes): each element goes to the chunk
    nearest to its centre in x / z (the chunk a car over it is nearest to). One dict per chunk, in nfs-web axes
    (x = game x, y = game z, z = game y), world coordinates:
    - `vertices`: x, y, z of the faces' corners (shared within the chunk)
    - `faces`: 4 vertex indices per face in the game's corner order (-1 as the fourth of a triangle); `surfaces`: the
      surface word of each (& 0xf the surface type, 0 not drivable)
    - `edges`: x0, y0, z0, x1, y1, z1 per wall edge in its stored direction; `edge_flags`: its flags byte
    - `cylinders`: x, y, radius, min z, max z per cylinder object; `cylinder_kinds`: what it does (0 never hit, 1
      knocked over, 2 solid, 3 driven through); `cylinder_articles`: the index of its article in the CRP (the
      `article` of the chunks' "articles.json" and of the templates; a scene object's: its template's)
    - `boxes`: the four footprint corners (x, y each), the centre (x, y) and radius of the near test, min z, max z per
      box object; `box_kinds`, `box_articles` as the cylinders'"""
    centres = np.array([[p[0], p[2]] for p in chunk_positions], dtype=np.float64)
    files = [
        {
            'format_version': NFS5_COLLISION_FORMAT_VERSION,
            'vertices': [],
            'faces': [],
            'surfaces': [],
            'edges': [],
            'edge_flags': [],
            'cylinders': [],
            'cylinder_kinds': [],
            'cylinder_articles': [],
            'boxes': [],
            'box_kinds': [],
            'box_articles': [],
        }
        for _ in chunk_positions
    ]
    vertex_maps = [{} for _ in chunk_positions]

    def nearest(x, z):
        return int(np.argmin((centres[:, 0] - x) ** 2 + (centres[:, 1] - z) ** 2))

    for corners, surface in world.faces:
        k = nearest(sum(float(c[0]) for c in corners) / len(corners), sum(float(c[2]) for c in corners) / len(corners))
        f = files[k]
        indices = []
        for c in corners:
            key = (_r(c[0]), _r(c[2]), _r(c[1]))
            index = vertex_maps[k].get(key)
            if index is None:
                index = len(f['vertices']) // 3
                vertex_maps[k][key] = index
                f['vertices'].extend(key)
            indices.append(index)
        f['faces'].extend(indices + [-1] * (4 - len(indices)))
        f['surfaces'].append(surface)
    for p0, p1, flags in world.edges:
        f = files[nearest((float(p0[0]) + float(p1[0])) / 2, (float(p0[2]) + float(p1[2])) / 2)]
        f['edges'].extend([_r(p0[0]), _r(p0[2]), _r(p0[1]), _r(p1[0]), _r(p1[2]), _r(p1[1])])
        f['edge_flags'].append(flags)
    for o in world.objects:
        if o[0] == 'cylinder':
            _, centre, radius, lo, hi, kind, article = o
            f = files[nearest(float(centre[0]), float(centre[2]))]
            f['cylinders'].extend([_r(centre[0]), _r(centre[2]), _r(radius), _r(lo), _r(hi)])
            f['cylinder_kinds'].append(kind)
            f['cylinder_articles'].append(article)
        else:
            _, corners, centre, radius, lo, hi, kind, article = o
            f = files[nearest(float(centre[0]), float(centre[1]))]
            f['boxes'].extend([_r(x) for c in corners for x in c] + [_r(centre[0]), _r(centre[1]), _r(radius)])
            f['boxes'].extend([_r(lo), _r(hi)])
            f['box_kinds'].append(kind)
            f['box_articles'].append(article)
    return files
