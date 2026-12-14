"""The terrain chunks of an NFS5 (Porsche Unleashed) track CRP ("karT") as the converter exports it for the GUI's track
viewer and nfs-web: one chunk per road piece of the race route (articles `RD<number> (<section> ...)`, 8 slices, 48 m
of a road each), in driving order, every other article with one of them. The game has no such unit: Porsche.exe keeps
the whole track and draws each article by its own sphere (Base `centre` / `radius`) each frame (0x47f890: a quadtree
over the articles, the view, the occluder lines of the CRP part " siV", the far distance of the camera's slice from
`<track>_forward.key` / `_backwards.key`, 600 m at most), never reading the article names.

The layout (`nfs5_track_chunks`) is made of the articles' spheres and the road spline only, not of their vertices: the
track editor's chunked export makes it again after every edit, cheaply, and a vertex moved within its article's sphere
leaves it as it is."""

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from serializers.misc.nfs5_road_network import nfs5_track_roads

# How far from the race route (m, in x / z) the centre of a road piece of it may lie: the pieces of the route are
# within 15 m of a slice on every track of the game, the nearest pieces of the roads leaving it 18 m and more away
NFS5_ROUTE_PIECE_REACH = 16.0

# track article name: <RD|CNK|OBJ><4-digit road piece number><L|C|R> (<section> <description>)
NFS5_TRACK_ARTICLE_NAME = re.compile(r'^(RD|CNK|OBJ)(\d{4})[LCR]\s*\((\d+)\s')

Point = Tuple[float, float, float]


def nfs5_parts(article: dict, identifier: str) -> List[Tuple[int, dict]]:
    """(index in the article's parts, part) of the parts of `identifier` of a CRP article"""
    return [
        (j, x['data'])
        for j, x in enumerate(article['parts'])
        if isinstance(x['data'], dict) and x['data'].get('identifier') == identifier
    ]


def nfs5_article_name(article: dict, index: int) -> str:
    """The article's name (its `emaN` part), `article_<index>` without one"""
    names = nfs5_parts(article, 'emaN')
    return names[0][1]['data'] if names else f'article_{index}'


def nfs5_article_base(article: dict) -> Tuple[Optional[int], Optional[dict]]:
    """(part index, data) of the article's Base part (`esaB`), (None, None) without one"""
    bases = nfs5_parts(article, 'esaB')
    return (bases[0][0], bases[0][1]['data']) if bases else (None, None)


def nfs5_article_transform(article: dict) -> Tuple[Optional[int], Optional[List[float]]]:
    """(part index, matrix) of the article's placing `rt` part: the one of level 0, frame 0, no damage (the part id
    0x74720000 Porsche.exe looks up, 0x4781a0), else its first one; (None, None) without any (the vertices are where
    they are drawn)"""
    transforms = nfs5_parts(article, 'rt')
    for j, part in transforms:
        if not any(part['part_info'].values()):
            return j, part['data']
    return (transforms[0][0], transforms[0][1]['data']) if transforms else (None, None)


def nfs5_transform_point(m: Optional[List[float]], p: Point) -> Point:
    """A point of an article moved by its `rt` (16 floats, row vectors: x' = m0 x + m4 y + m8 z + m12), as it is"""
    if m is None:
        return tuple(p)
    return tuple(m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] for r in range(3))


def nfs5_article_centre(article: dict) -> Optional[Point]:
    """The centre of the article's sphere (Base `centre`, through its `rt`: an instance's is in its own frame), CRP
    coordinates; None without a Base part"""
    _, base = nfs5_article_base(article)
    if base is None:
        return None
    centre = base['centre']
    return nfs5_transform_point(nfs5_article_transform(article)[1], (centre['x'], centre['y'], centre['z']))


def nfs5_track_spline(data: dict) -> Tuple[Optional[int], List[dict], List[int]]:
    """(index of the "DmiS" common part, its slices, the "TmiS" slice counts) of a track CRP"""
    index, slices, lengths = None, [], []
    for k, x in enumerate(data['common_parts']):
        if not isinstance(x['data'], dict):
            continue
        if x['data'].get('identifier') == 'DmiS':
            index, slices = k, x['data']['data']
        elif x['data'].get('identifier') == 'TmiS':
            lengths = x['data']['data']
    return index, slices, lengths


def nfs5_chunk_road_pieces(piece_centers: Dict[tuple, tuple], route: List[tuple], closed: bool) -> List[tuple]:
    """The road pieces of an NFS5 track that make its terrain chunks, in chunk order. `piece_centers`: the centre (x,
    y, z) of every road piece (section, number) of the track (articles named `RD<number> (<section> ...)`: 8 slices,
    48 m of a road each); `route`: x, z of the slices of the race route in driving order (`nfs5_track_roads`). The
    chunks are the pieces of the route (within `NFS5_ROUTE_PIECE_REACH` of a slice), in the order of their slices: a
    race drives through sections of several numbers (11 on Autobahn, the Monte Carlo circuits partly against the
    piece numbers). A circuit (`closed`) starts with the first piece of the section with the most pieces on it.
    Without a route, or with no piece on it: the pieces of the section with the most pieces, by number"""
    import numpy as np

    def largest_section(keys):
        counts = defaultdict(int)
        for section, _ in keys:
            counts[section] += 1
        return max(counts, key=lambda section: (counts[section], section))

    keys = sorted(piece_centers)
    if not keys:
        return []
    on_route = []
    if route:
        slices = np.array(route, dtype=np.float64)
        for key in keys:
            distances = np.hypot(slices[:, 0] - piece_centers[key][0], slices[:, 1] - piece_centers[key][2])
            nearest = int(distances.argmin())
            if distances[nearest] <= NFS5_ROUTE_PIECE_REACH:
                on_route.append((nearest, key))
    if not on_route:
        section = largest_section(keys)
        return [key for key in keys if key[0] == section]
    pieces = [key for _, key in sorted(on_route)]
    if closed:
        section = largest_section(pieces)
        start = pieces.index(min(key for key in pieces if key[0] == section))
        pieces = pieces[start:] + pieces[:start]
    return pieces


def track_templates(data: dict) -> Dict[int, dict]:
    """The template articles of an NFS5 track CRP by article index: Base flags 0x8000 on an article with a `rt` part 0
    (level of detail, animation index and damage 0: the part id 0x74720000 the game looks up; Porsche.exe 0x4781a0: the
    instance bundle's templates, drawn only as scene instances or as pieces of a knocked object, e.g. the exploding
    crate's planks BX01..BX15). Each: `name` (`template_<tag>`, `_a<index>` added for a tag that repeats), `tag`,
    `article`, `position` (the `rt` translation) and `rows` (its 3x3 part, rows: v' = v M) in CRP coordinates (Y up)"""
    found = {}
    for i, article in enumerate(data['articles']):
        parts = [x['data'] for x in article['parts'] if isinstance(x['data'], dict)]
        base = next((p['data'] for p in parts if p.get('identifier') == 'esaB'), None)
        rt = next((p['data'] for p in parts if p.get('identifier') == 'rt' and not any(p['part_info'].values())), None)
        if not base or not (base['flags'] & 0x8000) or rt is None:
            continue
        tag = base['tag']
        tag = (tag.decode('latin-1') if isinstance(tag, bytes) else str(tag)).rstrip('\x00')
        found[i] = {
            'tag': tag,
            'article': i,
            'position': [rt[12], rt[13], rt[14]],
            'rows': [rt[0], rt[1], rt[2], rt[4], rt[5], rt[6], rt[8], rt[9], rt[10]],
        }
    tag_counts = defaultdict(int)
    for t in found.values():
        tag_counts[t['tag']] += 1
    for t in found.values():
        safe = re.sub(r'[^0-9A-Za-z-]', '-', t['tag']) or 'none'
        t['name'] = f'template_{safe}' + (f'_a{t["article"]}' if tag_counts[t['tag']] > 1 else '')
    return found


@dataclass
class Nfs5TrackChunks:
    """The chunks of a track (`nfs5_track_chunks`), CRP coordinates (Y up)"""

    # the centre of each chunk's road piece (its pivot), the road's heading there (atan2(x, z) to the next chunk)
    positions: List[Point]
    orientations: List[float]
    # the chunk of every article, None for a template (`track_templates`: not drawn where it is) and an article without
    # a Base part
    article_chunks: List[Optional[int]]
    # the chunk of every slice of the road spline: the chunk nearest to it in x / z
    slice_chunks: List[int]
    # `nfs5_track_roads`: the race route (each point's `chunk` added), whether it is a circuit, the other roads, the
    # sections of the spline
    route: List[dict]
    closed: bool
    roads: List[dict]
    sections: List[List[int]]
    templates: Dict[int, dict]
    names: List[str]

    def nearest(self, x: float, z: float) -> int:
        """The chunk nearest to a point in x / z, 0 without chunks"""
        if not self.positions:
            return 0
        return min(
            range(len(self.positions)), key=lambda k: (self.positions[k][0] - x) ** 2 + (self.positions[k][2] - z) ** 2
        )


def nfs5_track_chunks(data: dict) -> Nfs5TrackChunks:
    """The chunks of a track CRP: a chunk per road piece of the race route (`nfs5_chunk_road_pieces`: a chain along the
    route, closed on a circuit), at the mean of the sphere centres of the piece's articles (`nfs5_article_centre`). An
    article named with a road piece number goes to the chunk of the road piece of its section it is numbered in, when
    that piece is a chunk; every other article (the roads off the route, unnamed objects) to the chunk nearest to its
    centre. Without road pieces on the route: one chunk at the mean of the centres"""
    import bisect

    import numpy as np

    articles = data['articles']
    names = [nfs5_article_name(a, i) for i, a in enumerate(articles)]
    templates = track_templates(data)
    centres = [None if i in templates else nfs5_article_centre(a) for i, a in enumerate(articles)]
    _, slices, lengths = nfs5_track_spline(data)
    roads = nfs5_track_roads(slices or [], lengths or [])
    placed = [i for i, c in enumerate(centres) if c is not None]
    parsed = {i: NFS5_TRACK_ARTICLE_NAME.match(names[i]) for i in placed}
    piece_articles = defaultdict(list)
    for i, m in parsed.items():
        if m and m.group(1) == 'RD':
            piece_articles[(m.group(3), int(m.group(2)))].append(i)
    mean = lambda points: tuple(sum(p[k] for p in points) / len(points) for k in range(3))
    piece_centers = {key: mean([centres[i] for i in members]) for key, members in piece_articles.items()}
    chunk_pieces = nfs5_chunk_road_pieces(
        piece_centers, [(p['position']['x'], p['position']['z']) for p in roads['route']], roads['closed']
    )
    positions = [piece_centers[key] for key in chunk_pieces]
    if not positions and placed:
        positions = [mean([centres[i] for i in placed])]
    chunk_of_piece = {key: k for k, key in enumerate(chunk_pieces)}
    section_numbers = defaultdict(list)
    for section, number in sorted(piece_articles):
        section_numbers[section].append(number)
    chunks = Nfs5TrackChunks(
        positions=positions,
        orientations=[],
        article_chunks=[None] * len(articles),
        slice_chunks=[],
        route=roads['route'],
        closed=roads['closed'],
        roads=roads['roads'],
        sections=roads['sections'],
        templates=templates,
        names=names,
    )
    if not positions:
        return chunks
    xz = np.array([[p[0], p[2]] for p in positions], dtype=np.float64)

    def nearest_all(points: List[Tuple[float, float]]) -> List[int]:
        if not points:
            return []
        p = np.array(points, dtype=np.float64)
        return [int(k) for k in ((p[:, None, :] - xz[None, :, :]) ** 2).sum(axis=2).argmin(axis=1)]

    for i, m in parsed.items():
        chunk = None
        if m and m.group(3) in section_numbers:
            # with the road piece of its section it is numbered in, when that one is a chunk
            numbers = section_numbers[m.group(3)]
            number = numbers[max(bisect.bisect_right(numbers, int(m.group(2))) - 1, 0)]
            chunk = chunk_of_piece.get((m.group(3), number))
        chunks.article_chunks[i] = chunk
    rest = [i for i in placed if chunks.article_chunks[i] is None]
    for i, k in zip(rest, nearest_all([(centres[i][0], centres[i][2]) for i in rest])):
        chunks.article_chunks[i] = k
    chunks.slice_chunks = nearest_all([(s['position']['x'], s['position']['z']) for s in slices])
    for point in chunks.route:
        point['chunk'] = chunks.slice_chunks[point['slice']]

    def heading(k):
        if len(positions) < 2:
            return 0
        a, b = (positions[k], positions[k + 1]) if k < len(positions) - 1 else positions[-2:]
        return math.atan2(b[0] - a[0], b[2] - a[2])

    chunks.orientations = [heading(k) for k in range(len(positions))]
    if not chunks.route:
        steps = [math.dist(positions[k], positions[k + 1]) for k in range(len(positions) - 1)]
        chunks.closed = bool(steps) and math.dist(positions[0], positions[-1]) < 2 * max(steps)
    return chunks
