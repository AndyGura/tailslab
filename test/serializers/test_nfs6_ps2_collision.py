import unittest

import numpy as np


class TestNfs6Ps2Collision(unittest.TestCase):
    """NFS Hot Pursuit 2 (PS2) collision files (serializers/nfs6_ps2_collision.py): the topology polygons by chunk"""

    @staticmethod
    def polygon(x, y, z, terrain='ROAD', wall=False, quad=True, heights_x4=False, z_base=0):
        return {
            'terrain': terrain,
            'flags': {'quad': quad, 'wall': wall, 'heights_x4': heights_x4, 'ceiling': False, 'not_last_ground': False},
            'z_base': z_base,
            'x': x,
            'y': y,
            'z': z,
        }

    def test_polygons_should_have_the_games_corners_and_no_copies(self):
        from serializers.nfs6_ps2_collision import nfs6_ps2_topology_polygons

        ground = self.polygon([0, 8, 8, 0], [0, 0, 8, 8], [0.5, 0.5, 1, 1], z_base=-10)
        wall = self.polygon([0, 0, 0, 0], [0, 0, 8, 8], [-127, 127, 127, -127], 'SOLID_WALL', True, heights_x4=True)
        chunks = [{'data': {'chunk_id': 0x34132, 'polygons': [ground, wall, ground]}}]
        corners, terrains, flags = nfs6_ps2_topology_polygons(chunks)
        self.assertEqual(len(corners), 2)
        np.testing.assert_allclose(corners[0], [[0, 0, -9.5], [8, 0, -9.5], [8, 8, -9], [0, 8, -9]])
        # heights times 4: the side walls stand from -508 to 508 m
        np.testing.assert_allclose(corners[1][:, 2], [-508, 508, 508, -508])
        self.assertEqual(terrains.tolist(), [1, 17])
        self.assertEqual(flags.tolist(), [0x10, 0x16])

    def test_polygons_should_go_with_the_chunk_drawn_there(self):
        from serializers.nfs6_ps2_collision import assign_polygons_to_chunks

        def square(x0, z):
            a, b, c, d = [x0, 0, z], [x0 + 10, 0, z], [x0 + 10, 10, z], [x0, 10, z]
            return np.array([[a, b, c], [a, c, d]], dtype=np.float64)

        # chunk 0 under x 0..10 at height 0 and a bridge of chunk 2 over it at 8 m; chunk 1 under x 10..20
        triangles = [square(0, 0), square(10, 0), square(0, 8)]
        centres = np.array([[5, 5, 0.1], [5, 5, 7.9], [15, 5, 0], [5, 5, 30], [100, 5, 0]], dtype=np.float64)
        stats = {}
        result = assign_polygons_to_chunks(centres, triangles, stats)
        # the last two by the nearest triangle: none over them within the height tolerance
        self.assertEqual(result.tolist(), [0, 2, 1, 2, 1])
        self.assertEqual(stats, {'over': 3, 'nearest': 2})

    def test_walls_should_go_with_the_chunk_drawn_at_their_foot(self):
        from serializers.nfs6_ps2_collision import assign_polygons_to_chunks, polygon_centres, polygon_height_ranges

        def square(x0, z):
            a, b, c, d = [x0, 0, z], [x0 + 10, 0, z], [x0 + 10, 10, z], [x0, 10, z]
            return np.array([[a, b, c], [a, c, d]], dtype=np.float64)

        # a road 140 m up (chunk 1) with a side wall from -508 to 508 m 1 m beside it, and a valley floor (chunk 0) 3 m
        # from the wall: the wall's centre is at height 0, nearer to the valley than to the road it stands at
        triangles = [square(14, 0), square(0, 140)]
        wall = [[11, 0, -508], [11, 10, -508], [11, 10, 508], [11, 0, 508]]
        ground = [[0, 0, 140], [10, 0, 140], [10, 10, 140], [0, 10, 140]]
        corners = np.array([wall, ground], dtype=np.float64)
        flags = np.array([0x12, 0x10])
        ranges = polygon_height_ranges(corners, flags)
        self.assertEqual(ranges.tolist(), [[-508, 508], [140, 140]])
        centres = polygon_centres(corners, flags)
        self.assertEqual(assign_polygons_to_chunks(centres, triangles, height_ranges=ranges).tolist(), [1, 1])
        # by its centre alone the wall goes to the valley
        self.assertEqual(assign_polygons_to_chunks(centres, triangles).tolist(), [0, 1])

    def test_file_should_share_corners(self):
        from serializers.nfs6_ps2_collision import collision_json

        corners = np.array(
            [[[0, 0, 0], [1, 0, 0], [1, 1, 0], [1, 1, 0]], [[1, 0, 0], [2, 0, 0], [1, 1, 0], [1, 1, 0]]],
            dtype=np.float64,
        )
        data = collision_json(corners, np.array([1, 6]), np.array([0, 1]))
        self.assertEqual(data['format_version'], 1)
        self.assertEqual(len(data['vertices']), 3 * 4)
        self.assertEqual(data['polygons'], [0, 1, 2, 2, 1, 3, 2, 2])
        self.assertEqual(data['terrain'], [1, 6])
        self.assertEqual(data['flags'], [0, 1])


if __name__ == '__main__':
    unittest.main()
