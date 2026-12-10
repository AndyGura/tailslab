import re
from typing import Dict, List, Optional, Tuple

from library.read_blocks import (
    REMAINING,
    ArrayBlock,
    BytesBlock,
    DecimalBlock,
    DeclarativeCompoundBlock,
    IntegerBlock,
    ParsedByParent,
    TextFileBlock,
    source_text_field,
)
from resources.eac.fields.misc import Point3D
from resources.eac.maps.nfs5_spatial import Nfs5TrackSceneSpatialEditable

# NFS5 (Porsche Unleashed) track files next to `GameData/Track/<track>.crp`, read by Porsche.exe (nfs-web
# `decomp/nfs5/Porsche.exe.gzf`, addresses cited in the descriptions).

NFS5_JUNCTION_SIZE = 0x24
NFS5_WALL_EDGE_SIZE = 28


def is_nfs5_junctions_size(length: int) -> bool:
    return length > 0 and length % NFS5_JUNCTION_SIZE == 0


def is_nfs5_wall_edges_size(length: int) -> bool:
    return length >= 4 and (length - 4) % NFS5_WALL_EDGE_SIZE == 0


class Nfs5Junction(DeclarativeCompoundBlock):
    block_description = 'A junction of the road spline sections, 36 bytes'

    class Fields(DeclarativeCompoundBlock.Fields):
        index = (
            IntegerBlock(length=4),
            {'description': "The junction's index (equals the record index on Alps). Not read by the game"},
        )
        end_weights = (
            ArrayBlock(child=DecimalBlock(length=4), length=8),
            {
                'description': "Weight of each of the junction's ends, in the order the game lists them (Porsche.exe "
                '0x480b40): the branch probabilities (Alps junction 1: 1.0 / 0.15 / 0.85 for the arriving section '
                'and the two leaving ones); unused slots 0. Without the file the game uses 1 / (ends on that side)'
            },
        )


class Nfs5Junctions(DeclarativeCompoundBlock):
    block_description = (
        'Junction weights of an NFS5 track, `GameData/Track/<track>.jnc`: an array of '
        '[Nfs5Junction](#nfs5junction) (Porsche.exe 0x481080). The game builds the junctions from the sections '
        "of the road spline (the CRP's [CrpSimTPart](#crpsimtpart), 0x480900 / 0x480b40) and reads the file "
        'only when its size / 36 equals their number (every track file does: alps 6, autobahn 35, canyon 17, '
        'castle 24, coastal 6, farmland 14, foothills 6, forest 6, industrial 26, monaco1..5 4 / 6 / 11 / 10 / '
        '6, skidpad 1)'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        junctions = (
            ArrayBlock(
                child=Nfs5Junction(),
                byte_length=(REMAINING, 'file size'),
            ),
            {'description': 'The junctions'},
        )


class Nfs5WallEdge(DeclarativeCompoundBlock):
    block_description = 'A wall edge of the track collision, 28 bytes'

    class Fields(DeclarativeCompoundBlock.Fields):
        flags = (
            IntegerBlock(length=1),
            {
                'description': 'Bits 4..7 of the surface flags of the faces the edge comes from (`surface_flags` of '
                'the CRP materials): 0, 0x10, 0x20, 0x30, 0x50, 0x60'
            },
        )
        unk0 = (
            BytesBlock(length=3),
            {
                'is_unknown': True,
                'description': 'Not read (Porsche.exe 0x487e80): garbage, 2 patterns on most tracks, random on '
                'monaco1, monaco2 and skidpad',
            },
        )
        p0 = (Point3D(child=DecimalBlock(length=4)), {'description': 'First end'})
        p1 = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Second end. No edge of the game files is longer than 100 in x or z (the game would '
                'turn such an edge into a 1 m stub)'
            },
        )


class Nfs5WallEdges(DeclarativeCompoundBlock):
    block_description = (
        'Wall edges of an NFS5 track, `GameData/Track/<track>.edg`, read by Porsche.exe '
        '0x487e80 into the collision tree (`WTreeElem_Edge`). A cache: without the file the game builds the edges '
        'from all faces of the CRP (0x488590, pass 0 of 0x4750b0)'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (
            IntegerBlock(length=4),
            {
                'is_unknown': True,
                'description': 'Not read by the game: a checksum or a count of something (29087 on alps, with 7694 '
                'edges)',
            },
        )
        edges = (
            ArrayBlock(
                child=Nfs5WallEdge(),
                byte_length=(REMAINING, 'file size - 4'),
            ),
            {'description': 'The edges'},
        )


class _ScnValue(ParsedByParent):
    """A value of a track scene element, read by `Nfs5TrackScene`"""

    parsed_by = 'Nfs5TrackScene'
    size_doc = '1 word'


class ScnInt(_ScnValue, IntegerBlock):
    block_description = 'Integer in text, read with fscanf `%d`'

    def __init__(self, **kwargs):
        super().__init__(length=4, is_signed=True, **kwargs)


class ScnFloat(_ScnValue, DecimalBlock):
    block_description = 'Decimal number in text, read with fscanf `%f` (the files write 6 decimals)'

    def __init__(self, **kwargs):
        super().__init__(length=4, **kwargs)


class ScnPoint(_ScnValue, Point3D):
    size_doc = '3 words'

    def __init__(self, **kwargs):
        super().__init__(child=DecimalBlock(length=4), **kwargs)


class Nfs5AudioElement(_ScnValue, DeclarativeCompoundBlock):
    block_description = (
        'A sound source of a track scene, `AUDIO_ELEMENT` (CAudioElem, constructor 0x4ab5f0, reader 0x4ab6f0): its '
        'version (`%d`), then for versions 1..4 the position (`%f %f %f`) and `%d %d %f %f %d %d %d %d %d %d`, '
        'version 3 one `%d` more, version 4 two (every element of the game files is version 4); versions 2..4 then '
        "read two lines with fgets (the rest of the last line, then the element's name, `Audio Element`). The track's "
        'sound sources (0x4aef30) play `sound` near the listener (`distance`), again after `interval` + a random part '
        'of `interval_random` ticks, on one of 16 channels (0x4aeac0)'
    )
    size_doc = '?'

    class Fields(DeclarativeCompoundBlock.Fields):
        version = (ScnInt(), {'description': 'Version of the element: 1..4 read the fields below (4 in every file)'})
        position = (ScnPoint(), {'description': 'Position (CRP coordinates, meters)'})
        mode = (
            ScnInt(),
            {
                'description': 'How it plays (+0x88, 0x4aeac0): 1 a loop kept playing while in reach, 2 not panned, 3 '
                'panned to the left, 4 to the right; other values (0 in most files) panned by its direction from the '
                'listener'
            },
        )
        sound = (
            ScnInt(),
            {
                'description': 'The sound (+0x8a): an index of the sound table of the track (0x657310), 799..824 in '
                'the game files; negative or past the table: never played'
            },
        )
        distance = (
            ScnFloat(),
            {
                'description': 'Reach in meters (+0x8c): the source takes a channel while the listener is nearer than '
                'this + 100 m (0x4aef30: in x / z, the larger difference + 0.25 x the smaller one) and is heard '
                'within it (0x4aeac0)'
            },
        )
        inner_distance = (
            ScnFloat(),
            {
                'is_unknown': True,
                'description': 'A distance in meters (+0x90), half of `distance` in most elements: the volume changes '
                'by it (0x4aeac0, not traced further)',
            },
        )
        interval = (
            ScnInt(),
            {
                'description': 'Ticks from one play to the next (+0x94); 0 with `interval_random` 0: played once when '
                'the listener comes in reach'
            },
        )
        interval_random = (
            ScnInt(),
            {'description': 'A random number of ticks below it is added to `interval` when it is 2 or more (+0x96)'},
        )
        repeats = (
            ScnInt(),
            {'description': 'Times the sound is played again each time it plays (+0x98, the channel counts them down)'},
        )
        repeats_random = (
            ScnInt(),
            {'description': 'A random number of repeats up to it is added to `repeats` (+0x9a)'},
        )
        next_tick = (
            ScnInt(),
            {
                'description': 'The tick it plays next (+0x9e), the state at the time the file was saved by the '
                'track editor; the game sets it when the sound plays'
            },
        )
        channel = (
            ScnInt(),
            {
                'description': 'The channel playing it (+0xa0), -1 none: the state at the time the file was saved; '
                'the game sets it back to -1 when the channel plays another source'
            },
        )
        unk0 = (
            ScnInt(),
            {'is_unknown': True, 'description': 'Versions 3 and 4 (+0x9c): 10..79 in the game files, not traced'},
        )
        unk1 = (
            ScnInt(),
            {
                'is_unknown': True,
                'description': 'Version 4, a byte (+0x78): 0 or 1, drawn by the debug view only (0x4abbb0)',
            },
        )


# the values of an AUDIO_ELEMENT after its position, by version (Porsche.exe 0x4ab6f0): their fields, 'd' read with
# `%d`, 'f' with `%f`
_AUDIO_VALUES = [
    ('mode', 'd'),
    ('sound', 'd'),
    ('distance', 'f'),
    ('inner_distance', 'f'),
    ('interval', 'd'),
    ('interval_random', 'd'),
    ('repeats', 'd'),
    ('repeats_random', 'd'),
    ('next_tick', 'd'),
    ('channel', 'd'),
    ('unk0', 'd'),
    ('unk1', 'd'),
]
_AUDIO_VALUE_COUNTS = {1: 10, 2: 10, 3: 11, 4: 12}
_SCN_WORD = re.compile(rb'\S+')
_SCN_INT = re.compile(rb'[+-]?\d+')
_SCN_FLOAT = re.compile(rb'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')


def _scn_audio_elements(raw: bytes) -> List[Tuple[dict, Dict[str, Tuple[int, int]]]]:
    """The AUDIO_ELEMENTs of a scene file as Porsche.exe 0x46c220 reads it (fscanf `%s` word by word, an element's
    reader its own fields): the values of each one and where each of them is written ((start, end) of its word, the
    position's by `position.x`...). Elements of other versions read nothing and are left out"""
    elements = []
    at = 0

    def word():
        nonlocal at
        m = _SCN_WORD.search(raw, at)
        if m is None:
            return None
        at = m.end()
        return m

    def number(kind: str):
        m = word()
        if m is None:
            return None, None
        parsed = (_SCN_INT if kind == 'd' else _SCN_FLOAT).match(m.group())
        if parsed is None:
            return None, None
        value = int(parsed.group()) if kind == 'd' else float(parsed.group())
        return value, (m.start(), m.start() + parsed.end())

    def skip_line():
        nonlocal at
        end = raw.find(b'\n', at)
        at = len(raw) if end < 0 else end + 1

    while True:
        m = word()
        if m is None:
            break
        if m.group() != b'AUDIO_ELEMENT':
            continue
        version, _ = number('d')
        count = _AUDIO_VALUE_COUNTS.get(version)
        if count is None:
            continue
        values = {'version': version, 'position': {}}
        spans = {}
        for axis in 'xyz':
            values['position'][axis], spans[f'position.{axis}'] = number('f')
        for name, kind in _AUDIO_VALUES[:count]:
            values[name], spans[name] = number(kind)
        for name, _ in _AUDIO_VALUES[count:]:
            values[name] = 0
        if None in values['position'].values() or any(values[name] is None for name, _ in _AUDIO_VALUES):
            break
        if version >= 2:
            # fgets: the rest of the line, then the name line
            skip_line()
            skip_line()
        elements.append((values, spans))
    return elements


class Nfs5TrackScene(Nfs5TrackSceneSpatialEditable, TextFileBlock):
    block_description = (
        'A track scene of NFS5, `GameData/Track/<track>*.scn`: text, read by Porsche.exe 0x46c220 (see the '
        '`.scn` files above); the converter types its sound sources (`AUDIO_ELEMENT`, of `<track>_audio.scn`: '
        'the track editor moves them) and keeps the rest of the text as it is'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        source_text = source_text_field('the other elements, spacing and names')
        audio_elements = (
            ArrayBlock(child=Nfs5AudioElement(), length=None),
            {'description': 'The sound sources (`AUDIO_ELEMENT` of versions 1..4), in file order'},
        )

    def new_data(self, patch=None):
        return {'source_text': '', 'audio_elements': []}

    def parse_text(self, raw: bytes) -> dict:
        return {
            'source_text': raw.decode('latin-1'),
            'audio_elements': [values for values, _ in _scn_audio_elements(raw)],
        }

    def render(self, data) -> Tuple[bytes, Dict[str, int]]:
        """The text as read, the changed values of its sound sources written over their words: `%f` (6 decimals),
        `%d`"""
        raw = data['source_text'].encode('latin-1')
        read = _scn_audio_elements(raw)
        patches = []
        for (old, spans), new in zip(read, data['audio_elements']):
            for key, span in spans.items():
                name, _, axis = key.partition('.')
                before = old[name][axis] if axis else old[name]
                after = new[name][axis] if axis else new[name]
                if after == before:
                    continue
                text = f'{float(after):f}' if axis or dict(_AUDIO_VALUES).get(name) == 'f' else str(int(after))
                patches.append((span, text.encode('latin-1')))
        res = bytearray(raw)
        for (start, end), text in sorted(patches, reverse=True):
            res[start:end] = text
        first = raw.find(b'AUDIO_ELEMENT')
        return bytes(res), {'audio_elements': max(first, 0)}
