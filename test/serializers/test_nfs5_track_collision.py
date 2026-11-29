import math
import unittest

import numpy as np

from serializers.misc.nfs5_track_collision import (
    COLLIDE_BOX,
    COLLIDE_CYLINDER,
    COLLIDE_SMACKABLE,
    _footprint,
    find_definition,
    parse_animdefs,
    parse_scene_geoms,
)


class TestNfs5Animdefs(unittest.TestCase):
    TEXT = (
        b'// a comment with section:anim{ tag=XXXX; }\r\n'
        b'SECTION:Audio\r\n{\r\n\ttag=TRAN;\r\n\tSECTION:Sound\r\n\t{\r\n\t\tPatchID=833;\r\n\t}\r\n}\r\n'
        b'SECTION:ANIM\r\n{\r\n\ttag=ENDW;\r\n\tcollideType=kBox;\r\n}\r\n'
        b'SECTION:ANIM\r\n{\r\n\ttag=BUSH;\r\n\tcollideType=kCylinder;\r\n\tradius=0.5;\r\n\tdrivethru=1;\r\n}\r\n'
        b'SECTION:ANIM\r\n{\r\n\ttag=GAS;\r\n\tcollideType=kSmackable;\r\n\tmass=90;\r\n'
        b'\tSECTION:Piece\r\n\t{\r\n\t\tbaseGroup=GASB;\r\n\t\tquatGroup=GASQ;\r\n\t}\r\n}\r\n'
    )

    def test_definitions(self):
        defs = parse_animdefs(self.TEXT)
        self.assertEqual(len(defs), 3)
        endw, bush, gas = defs
        self.assertEqual(endw.tag, int.from_bytes(b'ENDW', 'little'))
        self.assertEqual(endw.collide_type, COLLIDE_BOX)
        self.assertEqual(bush.collide_type, COLLIDE_CYLINDER)
        # the filtered text drops '.': 0.5 reads 05
        self.assertEqual(bush.radius, 5.0)
        self.assertTrue(bush.drivethru)
        self.assertEqual(gas.tag, int.from_bytes(b'GAS\0', 'little'))
        self.assertEqual(gas.collide_type, COLLIDE_SMACKABLE)
        self.assertEqual(gas.pieces, [(int.from_bytes(b'GASB', 'little'), int.from_bytes(b'GASQ', 'little'))])

    def test_unknown_tag_gets_the_first_definition(self):
        defs = parse_animdefs(self.TEXT)
        self.assertIs(find_definition(defs, int.from_bytes(b'SGN1', 'little')), defs[0])
        self.assertIsNone(find_definition(defs, 0))


class TestNfs5Footprint(unittest.TestCase):
    def test_turned_rectangle(self):
        # a 4 x 1 rectangle turned 30 degrees about y, its corners (x, y, z) at height 2
        a = math.radians(30)
        points = []
        for x, z in ((-2, -0.5), (2, -0.5), (2, 0.5), (-2, 0.5)):
            points.append(
                (
                    np.float32(x * math.cos(a) + z * math.sin(a)),
                    np.float32(2),
                    np.float32(-x * math.sin(a) + z * math.cos(a)),
                )
            )
        corners = _footprint(points)
        xs = sorted(round(float(c[0]), 2) for c in corners)
        zs = sorted(round(float(c[2]), 2) for c in corners)
        self.assertEqual(xs, sorted(round(float(p[0]), 2) for p in points))
        self.assertEqual(zs, sorted(round(float(p[2]), 2) for p in points))
        self.assertTrue(all(c[1] == 0 for c in corners))


class TestNfs5SceneGeoms(unittest.TestCase):
    def test_geom_elements_and_start_file(self):
        audio = b'AUDIO_ELEMENT 1 0 0 0\r\nGEOM_ELEMENT 1 1 2 3 1 0 0 0 1 0 0 0 1 1145980243 0 0 0 0 0\r\n'
        start = (
            b'TRIGGER_ELEMENT 5 1 2 3 1 0 0 0 1 0 0 0 1 2 0 1.0\r\n'
            b'GEOM_ELEMENT 5 10 20 30 0 0 1 0 1 0 -1 0 0 0 1129270354 0 0 0 0 0 50 100 200\r\nGeometry Element\r\n'
        )
        files = [('alps_fstart.scn', start), ('Alps_Audio.scn', audio), ('alps_bstart.scn', b'GEOM_ELEMENT 1 0 0 0')]
        geoms = parse_scene_geoms('alps', files)
        self.assertEqual(len(geoms), 2)
        self.assertEqual(geoms[0][2], 1145980243)
        pos, rot, tag, scale = geoms[1]
        self.assertEqual([float(x) for x in pos], [10, 20, 30])
        self.assertEqual(tag, 1129270354)
        self.assertEqual([float(x) for x in scale], [50, 100, 200])
        self.assertEqual(len(parse_scene_geoms('alps', files, reverse=True)), 2)
