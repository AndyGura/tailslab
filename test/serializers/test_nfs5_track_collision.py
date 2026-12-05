import math
import unittest

import numpy as np

from serializers.misc.nfs5_track_collision import (
    COLLIDE_BOX,
    COLLIDE_CYLINDER,
    COLLIDE_SMACKABLE,
    OBJECT_SOLID,
    _footprint,
    build_collision_world,
    find_definition,
    nfs5_chunk_collision_files,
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

    def test_definitions_end_at_a_section_that_is_no_piece(self):
        # "section:pieces{" is no "section:piece{": the exe reads from NULL there
        text = (
            b'SECTION:ANIM\r\n{\r\n\ttag=ENDW;\r\n\tcollideType=kBox;\r\n}\r\n'
            b'SECTION:ANIM\r\n{\r\n\ttag=GAS;\r\n\tSECTION:Pieces\r\n\t{\r\n\t\tbaseGroup=GASB;\r\n\t}\r\n}\r\n'
            b'SECTION:ANIM\r\n{\r\n\ttag=BUSH;\r\n\tcollideType=kCylinder;\r\n}\r\n'
        )
        defs = parse_animdefs(text)
        self.assertEqual([d.tag for d in defs], [int.from_bytes(b'ENDW', 'little'), int.from_bytes(b'GAS\0', 'little')])
        self.assertEqual(defs[1].pieces, [(0, 0)])
        # a file cut off in a piece
        self.assertEqual(len(parse_animdefs(b'SECTION:ANIM\r\n{\r\n\ttag=GAS;\r\n\tSECTION:Piece')), 1)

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


class TestNfs5CollisionWorld(unittest.TestCase):
    """The collision world of the skid pad (test/samples/nfs5_track: skidpad.crp, skidpad.edg, the game's animdefs.txt)"""

    @staticmethod
    def _files():
        import io

        from resources.eac.compressions.ref_pack import RefPackCompression

        def read(name):
            with open(f'test/samples/nfs5_track/{name}', 'rb') as f:
                return f.read()

        raw = read('skidpad.crp')
        crp = bytes(RefPackCompression().uncompress(io.BytesIO(raw), len(raw))) if raw[1:2] == b'\xfb' else raw
        return crp, read('skidpad.edg'), read('animdefs.txt')

    def test_world_has_faces_edges_and_objects_with_their_articles(self):
        crp, edg, animdefs = self._files()
        world = build_collision_world(crp, edg, animdefs, 'skidpad', [])
        self.assertEqual((len(world.faces), len(world.edges), len(world.objects)), (2069, 167, 19))
        self.assertTrue(world.has_edges_file)
        self.assertEqual({o[0] for o in world.objects}, {'box'})
        self.assertEqual({o[-2] for o in world.objects}, {OBJECT_SOLID})
        self.assertTrue(all(isinstance(o[-1], int) and o[-1] >= 0 for o in world.objects))
        self.assertEqual(world.scene_instances, [])
        # by chunk: every element in one chunk, the objects' articles with them
        files = nfs5_chunk_collision_files(world, [(0, 0, 0), (1000, 0, 1000)])
        self.assertEqual(sum(len(f['surfaces']) for f in files), 2069)
        self.assertEqual(sum(len(f['edge_flags']) for f in files), 167)
        self.assertEqual(sorted(a for f in files for a in f['box_articles']), sorted(o[-1] for o in world.objects))
        self.assertTrue(all(len(f['boxes']) == 13 * len(f['box_kinds']) for f in files))

    def test_world_without_the_edges_file_has_no_walls(self):
        crp, _, animdefs = self._files()
        world = build_collision_world(crp, None, animdefs, 'skidpad', [])
        self.assertFalse(world.has_edges_file)
        self.assertEqual((len(world.faces), len(world.edges)), (2069, 0))

    def test_scene_objects_are_instances_of_the_templates(self):
        crp, edg, animdefs = self._files()
        tag = int.from_bytes(b'FNSH', 'little')
        start = (
            f'GEOM_ELEMENT 5 10 20 30 0 0 1 0 1 0 -1 0 0 0 {tag} 0 0 0 0 0 50 100 200\r\nGeometry Element\r\n'
        ).encode()
        forward = build_collision_world(crp, edg, animdefs, 'skidpad', [('skidpad_fstart.scn', start)])
        ((article, instance_tag, rows, position),) = forward.scene_instances
        self.assertEqual(instance_tag, tag)
        self.assertEqual([float(x) for x in position], [10, 20, 30])
        # the rotation's rows with the scale (percent) of each axis
        self.assertEqual([float(x) for x in rows], [0, 0, 2, 0, 1, 0, -0.5, 0, 0])
        self.assertGreaterEqual(article, 0)
        # the finish banner has no collision type: the world is the same
        plain = build_collision_world(crp, edg, animdefs, 'skidpad', [])
        self.assertEqual(len(forward.objects), len(plain.objects))
        # a reversed race reads the other start file
        backward = build_collision_world(crp, edg, animdefs, 'skidpad', [('skidpad_fstart.scn', start)], reverse=True)
        self.assertEqual(backward.scene_instances, [])
