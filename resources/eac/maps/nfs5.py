import re
from typing import Dict, List, Optional, Tuple

from library.exceptions import DataIntegrityException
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
from library.read_blocks.strings import UTF8Block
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


NFS5_FLARE_SIZE = 0x8C


def is_nfs5_flares_size(length: int) -> bool:
    return length > 0 and length % NFS5_FLARE_SIZE == 0


def _fourcc(description: str):
    return (
        UTF8Block(length=4, encoding='latin-1'),
        {
            'description': f"{description}: the game's FOURCC int, its bytes in reverse order (`yrts` is `stry`; "
            '`llun` = `null`: none)',
        },
    )


def _unused_dwords(count: int):
    return (
        ArrayBlock(child=IntegerBlock(length=4), length=count),
        {'description': 'Not read by the flare code (0x451940): 0 in the file', 'is_unknown': True},
    )


class Nfs5Flare(DeclarativeCompoundBlock):
    block_description = (
        'A flare, 0x8c bytes: how Porsche.exe draws a light (an effect part of type 2 of a track article, '
        "0x451940 from Render_DrawArticle 0x450010 / the effect queue 0x450d10, its tag the effect's `unk2`; the sun's "
        'lens flares are its records `suna`..`suni`). Two layers, each a square of `GameData/Render/common.fsh` image '
        "`texture` facing the camera (its sides the camera's right and up, 0x44f6e0), of side `size` x 0.1 m, centred "
        'on the light, in the colour `color`; added to the frame (source alpha, one), z tested, no z writes (THRASH '
        'state 0x39 = 0), pulled towards the camera by a depth bias of near x far / (far - near) x -250000 / d^2 / '
        "32768 (state 0x18; 1 / z' = 1 / z + 7.63 / d^2, d the distance of the light), drawn day and night while the "
        'article is'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        tag = _fourcc('The tag the lights name the flare by')
        textures = (
            ArrayBlock(child=UTF8Block(length=4, encoding='latin-1'), length=2),
            {
                'description': 'The image of each layer in `GameData/Render/common.fsh` (`GLAR`, `SPIK`, `BLUR`... '
                "the sun's `SUNA`, `FLR0`, `lens`), bytes reversed as `tag`; `llun` (null): the layer is not drawn "
                '(0x452120)'
            },
        )
        unused_0c = _unused_dwords(4)
        colors = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': 'The colour of each layer, 0xAARRGGBB (texel x colour, alpha too)'},
        )
        unused_24 = _unused_dwords(4)
        sizes = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {'description': "The side of each layer's square, 0.1 m units (0x5b2604)"},
        )
        unused_3c = _unused_dwords(4)
        flags = (
            IntegerBlock(length=4),
            {
                'description': 'Bit 2 (4, every record): the squares turned about the view axis by 120 x facing + '
                "3.6 x distance degrees (facing: the light's direction, the effect's `width`, against the camera's "
                'back axis); bit 0 (1): the alpha x facing, none below 0.1; bit 1 (2): the alpha x (facing - 0.95) x '
                '20; bit 5 (0x20): the size x facing; bit 6 (0x40): the size x (facing - 0.95) x 20, none below 1; '
                "bit 3 (8): the alpha flickers (up to 190 + 64 x random); bit 4 (0x10): the light's own phase (the "
                "effect's `height.x`) added to the blinking (0x4515f0)"
            },
        )
        phase = (IntegerBlock(length=4), {'description': 'Blinking: the sim ticks (64 per second) added to the clock'})
        on_ticks = (
            IntegerBlock(length=4),
            {
                'description': 'Blinking (when `on_ticks` or `off_ticks` is not 0): drawn while (phase + sim tick) % '
                '(on + off) <= on'
            },
        )
        off_ticks = (IntegerBlock(length=4), {'description': 'Blinking: the ticks off'})
        unused_5c = _unused_dwords(12)


class Nfs5Flares(DeclarativeCompoundBlock):
    block_description = (
        "The flares of NFS5's lights, `GameData/Render/flare.dat`: [Nfs5Flare](#nfs5flare) records of 0x8c bytes "
        '(Porsche.exe 0x4522b0 reads them all, a light finds its flare by tag, 0x452510)'
    )
    serializer = 'CompleteJsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        flares = (
            ArrayBlock(child=Nfs5Flare(), byte_length=(REMAINING, 'file size')),
            {'description': 'The flares'},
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
                'description': 'The sound (+0x8a): an index of the track sound table (0x657310, filled by 0x4affd0 '
                'from `GameData/Sounds/track.viv`: a bank is the number its name ends with, `atoi` of its last 7 '
                'characters, `crows1_006.bnk` 6; a later bank of a number replaces an earlier one; 1000 entries). '
                'Every bank holds one sound. Negative, past the table or without a bank: never played'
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
                'description': 'Full volume radius in meters (+0x90, 0x4aeac0), half of `distance` in most elements: '
                'nearer it plays at full volume (127); farther, the volume falls with the square of the distance past '
                'it, 127 x (1 - ((d - inner) / (distance - inner))^2), to 0 at `distance`. Modes 1, 6, 7 ignore it: '
                'their volume is (1 - (d / distance)^2) x 127 x a channel volume / 128'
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
            {
                'description': 'Volume in percent (+0x9c, versions 3 and 4; 0x4aeac0 plays at the volume above x it '
                '/ 100): 10..100 in the game files'
            },
        )
        unk1 = (
            ScnInt(),
            {
                'is_unknown': True,
                'description': 'Version 4, a byte (+0x78): 0 or 1, drawn by the debug view only (0x4abbb0)',
            },
        )


class ScnMatrix(_ScnValue, ArrayBlock):
    block_description = 'Rotation 3x3 in text, by rows, read with fscanf `%f` x 9'
    size_doc = '9 words'

    def __init__(self, **kwargs):
        super().__init__(child=DecimalBlock(length=4), length=9, **kwargs)


def _unknown_int(offset: int) -> tuple:
    return ScnInt(), {'is_unknown': True, 'description': f'+0x{offset:x} of the element, not traced'}


def _unknown_float(offset: int) -> tuple:
    return ScnFloat(), {'is_unknown': True, 'description': f'+0x{offset:x} of the element, not traced'}


class Nfs5GeomElement(_ScnValue, DeclarativeCompoundBlock):
    block_description = (
        'An object of a track scene, `GEOM_ELEMENT` (CGeomElem, constructor 0x46a0d0, reader 0x46a2b0; versions 4 '
        'and 5 in the game files, typed here): a scene instance of the track template article with its `tag` '
        '(0x46d1d0: the finish banners `FNSH`). Version 4: the position, the rotation, 8 `%d` (the tag the second, the '
        'low 16 bits of the eighth a signed scale percent for every axis); version 5: 7 `%d` (the tag the second), '
        'then the scale (`%f` x 3, percent); both then two fgets lines (the rest of the line, the name)'
    )
    size_doc = '?'

    class Fields(DeclarativeCompoundBlock.Fields):
        version = (ScnInt(), {'description': 'Version of the element (4 or 5 typed; 1..3 are kept as text)'})
        position = (ScnPoint(), {'description': 'Position (CRP coordinates, meters)'})
        rotation = (ScnMatrix(), {'description': 'Rotation 3x3, by rows (the rows of the instance matrix)'})
        unk78 = _unknown_int(0x78)
        tag = (
            ScnInt(),
            {'description': "The template article's object tag (+0x7c, 4 characters as an integer: `FNSH`...)"},
        )
        unk80 = _unknown_int(0x80)
        unk84 = _unknown_int(0x84)
        unk88 = _unknown_int(0x88)
        unk8c = _unknown_int(0x8C)
        unk90 = _unknown_int(0x90)
        scale_percent = (
            ScnInt(),
            {'description': 'Version 4: the low 16 bits a signed scale percent of every axis (0 in version 5)'},
        )
        scale = (ScnPoint(), {'description': 'Version 5: the scale percent of x, y, z (100 in version 4)'})


class Nfs5TriggerElement(_ScnValue, DeclarativeCompoundBlock):
    block_description = (
        'A trigger line of a track scene, `TRIGGER_ELEMENT` (CTriggerElem, vtable 0x5b4554, constructor 0x46dbe0, '
        'reader 0x46ddd0; versions 3..5 in the game files, typed here): the position, the rotation, a list (`%d %d %f '
        '%f %f %f %f` and 7, 9 or 10 `%d` by version: 14, 16, 17 values), the two ends of the line (`%f` x 6), `%d %f '
        '%f %f %d %f %f %f` and two fgets lines (the rest of the line, the name: `Start`, `End`...). The trigger list '
        '0x628170 (0x46c8d0) holds those of types 0, 1 and 2, 0x46d290(type) the first of a type: 2 the start (the '
        'race restart 0x410730 puts the grid on the road slice nearest to it), 1 the finish (its slice the finish '
        "fraction); the cameras' files' triggers are type 6"
    )
    size_doc = '?'

    class Fields(DeclarativeCompoundBlock.Fields):
        version = (ScnInt(), {'description': 'Version of the element (3..5 typed; 1, 2 are kept as text)'})
        position = (ScnPoint(), {'description': 'Position (CRP coordinates, meters)'})
        rotation = (ScnMatrix(), {'description': 'Rotation 3x3, by rows'})
        type = (
            ScnInt(),
            {
                'description': 'Trigger type (+0x7c): 2 the start, 1 the finish (0x46d290 finds them), 6 a camera '
                "switch of the cameras' files, 0 the others of the start files"
            },
        )
        unk80 = _unknown_int(0x80)
        unk84 = _unknown_float(0x84)
        width = (
            ScnFloat(),
            {'description': 'The length of the line, the distance between its two ends in the game files (+0x88)'},
        )
        unk8c = _unknown_float(0x8C)
        unk90 = _unknown_float(0x90)
        unk94 = _unknown_float(0x94)
        unkd4 = _unknown_int(0xD4)
        unkd6 = _unknown_int(0xD6)
        unkd8 = _unknown_int(0xD8)
        unkda = _unknown_int(0xDA)
        unkdc = _unknown_int(0xDC)
        unkde = _unknown_int(0xDE)
        unkec = _unknown_int(0xEC)
        unke0 = _unknown_int(0xE0)
        unka0 = _unknown_int(0xA0)
        unk9c = _unknown_int(0x9C)
        line_start = (ScnPoint(), {'description': 'One end of the trigger line (+0xa4)'})
        line_end = (ScnPoint(), {'description': 'The other end of the trigger line (+0xb0)'})
        unke4 = _unknown_int(0xE4)
        direction_bc = (
            ScnPoint(),
            {
                'is_unknown': True,
                'description': '+0xbc: a unit vector along the road when `unke4` is 1 or 2, not traced',
            },
        )
        unke8 = _unknown_int(0xE8)
        direction_c8 = (
            ScnPoint(),
            {'is_unknown': True, 'description': '+0xc8: a unit vector when `unke8` is set, not traced'},
        )


class Nfs5CameraElement(_ScnValue, DeclarativeCompoundBlock):
    block_description = (
        'A trackside camera of a track scene, `CAMERA_ELEMENT` (constructor 0x469230, vtable 0x5b4228, reader '
        '0x469330; version 4 in the game files, typed here): the position, the rotation, `%d %f %d`, `%d %d %d %d %d '
        '%f %d %f %f`, `%f %f %f` and two fgets lines (the rest of the line, the name: `c1`, `c2`...). The replay and '
        'TV cameras of the race, switched by the type 6 triggers of the same file'
    )
    size_doc = '?'

    class Fields(DeclarativeCompoundBlock.Fields):
        version = (ScnInt(), {'description': 'Version of the element (4 typed; 1..3 are kept as text)'})
        position = (ScnPoint(), {'description': 'Position (CRP coordinates, meters)'})
        rotation = (ScnMatrix(), {'description': 'Rotation 3x3, by rows: the view direction'})
        unk80 = _unknown_int(0x80)
        unk84 = _unknown_float(0x84)
        unk88 = _unknown_int(0x88)
        unk8c = _unknown_int(0x8C)
        unk7c = _unknown_int(0x7C)
        unk78 = _unknown_int(0x78)
        unk90 = _unknown_int(0x90)
        unkc0 = _unknown_int(0xC0)
        unk94 = _unknown_float(0x94)
        unk98 = _unknown_int(0x98)
        field_of_view = (
            ScnFloat(),
            {'description': 'Field of view in degrees in the game files (+0x9c: 45 on most), not traced'},
        )
        unka0 = _unknown_float(0xA0)
        target = (ScnPoint(), {'is_unknown': True, 'description': '+0xb4: 0 in the game files, not traced'})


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

_POSE = [('position', 'p'), ('rotation', 'm')]
_TRIGGER_LIST = [('type', 'd'), ('unk80', 'd')] + [(x, 'f') for x in ('unk84', 'width', 'unk8c', 'unk90', 'unk94')]
_TRIGGER_TAIL = [
    ('line_start', 'p'),
    ('line_end', 'p'),
    ('unke4', 'd'),
    ('direction_bc', 'p'),
    ('unke8', 'd'),
    ('direction_c8', 'p'),
]
_TRIGGER_SHORTS = [(x, 'd') for x in ('unkd4', 'unkd6', 'unkd8', 'unkda', 'unkdc', 'unkde', 'unkec')]
_GEOM_INTS = [(x, 'd') for x in ('unk78', 'tag', 'unk80', 'unk84', 'unk88', 'unk8c', 'unk90')]

# the elements typed, by their word: the data key, then by version the fields read after the version (Porsche.exe's
# readers: 'd' `%d`, 'f' `%f`, 'p' `%f` x 3, 'm' `%f` x 9) and the fgets lines after them; other versions are kept as
# text only
_SCN_ELEMENTS = {
    b'AUDIO_ELEMENT': (
        'audio_elements',
        {v: ([('position', 'p')] + _AUDIO_VALUES[:n], 2 if v >= 2 else 0) for v, n in _AUDIO_VALUE_COUNTS.items()},
    ),
    b'GEOM_ELEMENT': (
        'geom_elements',
        {
            4: (_POSE + _GEOM_INTS + [('scale_percent', 'd')], 2),
            5: (_POSE + _GEOM_INTS + [('scale', 'p')], 2),
        },
    ),
    b'TRIGGER_ELEMENT': (
        'trigger_elements',
        {
            3: (_POSE + _TRIGGER_LIST + _TRIGGER_SHORTS + _TRIGGER_TAIL, 2),
            4: (_POSE + _TRIGGER_LIST + _TRIGGER_SHORTS + [('unke0', 'd'), ('unka0', 'd')] + _TRIGGER_TAIL, 2),
            5: (
                _POSE
                + _TRIGGER_LIST
                + _TRIGGER_SHORTS
                + [('unke0', 'd'), ('unka0', 'd'), ('unk9c', 'd')]
                + _TRIGGER_TAIL,
                2,
            ),
        },
    ),
    b'CAMERA_ELEMENT': (
        'camera_elements',
        {
            4: (
                _POSE
                + [('unk80', 'd'), ('unk84', 'f'), ('unk88', 'd'), ('unk8c', 'd'), ('unk7c', 'd'), ('unk78', 'd')]
                + [('unk90', 'd'), ('unkc0', 'd'), ('unk94', 'f'), ('unk98', 'd'), ('field_of_view', 'f')]
                + [('unka0', 'f'), ('target', 'p')],
                2,
            ),
        },
    ),
}
# every field of each element kind (of its versions), the default of a field its version lacks
_SCN_ELEMENT_FIELDS = {
    key: list(dict.fromkeys(f for fields, _ in versions.values() for f in fields))
    for key, versions in _SCN_ELEMENTS.values()
}
_SCN_DEFAULTS = {'p': lambda: {'x': 0.0, 'y': 0.0, 'z': 0.0}, 'm': lambda: [0.0] * 9, 'd': lambda: 0, 'f': lambda: 0.0}
_SCN_WORD = re.compile(rb'\S+')
_SCN_INT = re.compile(rb'[+-]?\d+')
_SCN_FLOAT = re.compile(rb'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')


def _scn_elements(raw: bytes) -> Dict[str, List[Tuple[dict, Dict[str, Tuple[int, int]]]]]:
    """The typed elements of a scene file as Porsche.exe 0x46c220 reads it (fscanf `%s` word by word, an element's
    reader its own fields), by data key: the values of each one and where each of them is written ((start, end) of its
    word: `position.x`, `rotation.3`...). Elements of other versions read nothing here and are left out (their words
    are passed over as the game skips the words it does not know)"""
    elements = {key: [] for key, _ in _SCN_ELEMENTS.values()}
    at = 0

    def word():
        nonlocal at
        m = _SCN_WORD.search(raw, at)
        if m is None:
            return None
        at = m.end()
        return m

    def number(kind: str):
        # as fscanf `%d` / `%f`: the number at the start of the next word, the rest of the word left for the next read;
        # nothing taken when there is none
        nonlocal at
        m = word()
        if m is None:
            return None, None
        parsed = (_SCN_INT if kind == 'd' else _SCN_FLOAT).match(m.group())
        if parsed is None:
            at = m.start()
            return None, None
        at = m.start() + parsed.end()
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
        kind = _SCN_ELEMENTS.get(m.group())
        if kind is None:
            continue
        key, versions = kind
        version, _ = number('d')
        if version not in versions:
            continue
        fields, lines = versions[version]
        values = {'version': version}
        spans = {}
        complete = True
        for name, kind_of in fields:
            if kind_of in 'pm':
                parts = 'xyz' if kind_of == 'p' else range(9)
                value = {} if kind_of == 'p' else [0.0] * 9
                for part in parts:
                    value[part], spans[f'{name}.{part}'] = number('f')
                    complete = complete and value[part] is not None
                values[name] = value
            else:
                values[name], spans[name] = number(kind_of)
                complete = complete and values[name] is not None
        if not complete:
            # an element cut short: left out, the words after it read on
            continue
        for name, kind_of in _SCN_ELEMENT_FIELDS[key]:
            if name not in values:
                values[name] = _SCN_DEFAULTS[kind_of]()
        for _ in range(lines):
            skip_line()
        elements[key].append((values, spans))
    return elements


def _scn_value_text(kind: str, value) -> str:
    return f'{float(value):f}' if kind in 'fpm' else str(int(value))


class Nfs5TrackScene(Nfs5TrackSceneSpatialEditable, TextFileBlock):
    block_description = (
        'A track scene of NFS5, `GameData/Track/<track>*.scn`: text, read by Porsche.exe 0x46c220 (see the '
        '`.scn` files above); the converter types its sound sources (`AUDIO_ELEMENT`), objects (`GEOM_ELEMENT`), '
        'trigger lines (`TRIGGER_ELEMENT`) and cameras (`CAMERA_ELEMENT`) of the versions in the game files, and keeps '
        'the rest of the text as it is (no game file has a `PARTICLE_ELEMENT`). The track editor moves the sound '
        'sources of `<track>_audio.scn`, the triggers of the start file `<track>_fstart.scn` and the cameras of '
        '`<track>_cameras.scn`'
    )
    serializer = 'JsonSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        source_text = source_text_field('the other elements, spacing and names')
        audio_elements = (
            ArrayBlock(child=Nfs5AudioElement(), length=None, fixed_items=True),
            {'description': 'The sound sources (`AUDIO_ELEMENT` of versions 1..4), in file order'},
        )
        geom_elements = (
            ArrayBlock(child=Nfs5GeomElement(), length=None, fixed_items=True),
            {'description': 'The objects (`GEOM_ELEMENT` of versions 4, 5), in file order'},
        )
        trigger_elements = (
            ArrayBlock(child=Nfs5TriggerElement(), length=None, fixed_items=True),
            {'description': 'The trigger lines (`TRIGGER_ELEMENT` of versions 3..5), in file order'},
        )
        camera_elements = (
            ArrayBlock(child=Nfs5CameraElement(), length=None, fixed_items=True),
            {'description': 'The cameras (`CAMERA_ELEMENT` of version 4), in file order'},
        )

    def new_data(self, patch=None):
        return {'source_text': '', **{key: [] for key, _ in _SCN_ELEMENTS.values()}}

    def parse_text(self, raw: bytes) -> dict:
        elements = _scn_elements(raw)
        return {
            'source_text': raw.decode('latin-1'),
            **{key: [values for values, _ in read] for key, read in elements.items()},
        }

    def render(self, data) -> Tuple[bytes, Dict[str, int]]:
        """The text as read, the changed values of its typed elements written over their words: `%f` (6 decimals),
        `%d`. The elements stay those of the text: an element array of another length raises (its values would go to
        the elements of the text in file order, the ones after an added or removed element shifted into the next
        one's)"""
        raw = data['source_text'].encode('latin-1')
        read = _scn_elements(raw)
        patches = []
        for word, (key, versions) in _SCN_ELEMENTS.items():
            if len(data.get(key, [])) != len(read[key]):
                raise DataIntegrityException(
                    f'{len(data.get(key, []))} {word.decode()}s given for the {len(read[key])} of the scene text: '
                    'elements can not be added or removed, only their values changed'
                )
            kinds = dict(_SCN_ELEMENT_FIELDS[key])
            for (old, spans), new in zip(read[key], data.get(key, [])):
                for span_key, span in spans.items():
                    name, _, part = span_key.partition('.')
                    before, after = old[name], new[name]
                    if part:
                        index = int(part) if kinds[name] == 'm' else part
                        before, after = before[index], after[index]
                    if after == before:
                        continue
                    patches.append((span, _scn_value_text(kinds[name], after).encode('latin-1')))
        res = bytearray(raw)
        for (start, end), text in sorted(patches, reverse=True):
            # a value glued to the one before or after it (fscanf reads `7.5` as 7 and .5) written apart from it: a
            # longer one would run into its word
            if end < len(raw) and not raw[end : end + 1].isspace():
                text += b' '
            if start > 0 and not raw[start - 1 : start].isspace():
                text = b' ' + text
            res[start:end] = text
        offsets = {}
        for word, (key, _) in _SCN_ELEMENTS.items():
            offsets[key] = max(raw.find(word), 0)
        return bytes(res), offsets
