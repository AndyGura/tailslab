import json
import os
import tempfile
import unittest

import numpy as np

from serializers.misc.world_props import (
    prop_names,
    read_prop_obj,
    unique_names,
    write_placed_props_obj,
    write_prop,
)

# a quad: two triangles of 4 vertices
QUAD = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=np.float64)
QUAD_UVS = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
QUAD_TRIANGLES = np.array([[0, 1, 2], [0, 2, 3]])


class TestWorldProps(unittest.TestCase):
    def test_names_of_several_alike_should_take_their_keys(self):
        # any letter case: the names are folders
        self.assertEqual(
            prop_names({'1_2': 'WALL', '3_4': 'wall', '5_6': 'ROOF/A'}),
            {'1_2': 'WALL__1_2', '3_4': 'wall__3_4', '5_6': 'ROOF_A'},
        )
        self.assertEqual(
            unique_names({'0': 'Z0', '1': 'Z0'}, lambda name, key: f'{name}_{key}'), {'0': 'Z0_0', '1': 'Z0_1'}
        )

    def test_prop_should_write_its_vertices_parts_and_what_an_obj_cannot_hold(self):
        colors = np.array([[255, 0, 0, 255], [0, 255, 0, 127], [0, 0, 255, 0], [255, 255, 255, 255]], dtype=np.uint8)
        parts = [
            {'object': 'p0', 'triangles': QUAD_TRIANGLES[:1], 'texture': '0000abcd', 'blend': 'none'},
            {'object': 'p1', 'triangles': QUAD_TRIANGLES[1:], 'texture': None, 'blend': 'alpha'},
        ]
        with tempfile.TemporaryDirectory() as out:
            os.makedirs(os.path.join(out, 'textures'))
            open(os.path.join(out, 'textures', '0000abcd.png'), 'wb').close()
            write_prop(out, 'QUAD', {'name': 'QUAD', 'key': '1_2'}, QUAD, QUAD_UVS, parts, colors=colors)
            folder = os.path.join(out, 'props', 'QUAD')
            positions, rgb, uvs, normals, objects = read_prop_obj(os.path.join(folder, 'geometry.obj'))
            with open(os.path.join(folder, 'model.json')) as f:
                model = json.load(f)
            with open(os.path.join(folder, 'material.mtl')) as f:
                mtl = f.read()
        self.assertEqual(positions.tolist(), QUAD.tolist())
        # RGB / 255 in the OBJ, the alpha in model.json; V from the bottom
        self.assertEqual((rgb * 255).round().tolist(), colors[:, :3].tolist())
        self.assertEqual(model['vertex_alpha'], [255, 127, 0, 255])
        self.assertEqual(uvs[:, 1].tolist(), [1, 1, 0, 0])
        self.assertIsNone(normals)
        self.assertEqual(
            [(o, m, t.tolist()) for o, m, t in objects],
            [('p0', '0000abcd', [[0, 1, 2]]), ('p1', 'untextured', [[0, 2, 3]])],
        )
        self.assertEqual([p['object'] for p in model['parts']], ['p0', 'p1'])
        self.assertNotIn('triangles', model['parts'][0])
        self.assertIn('map_Kd ../../textures/0000abcd.png', mtl)
        self.assertIn('newmtl untextured', mtl)

    def test_prop_should_map_no_image_its_folder_lacks(self):
        # an NFSU race's own texture: named, written by the race's export, not the stream file's
        parts = [{'object': 'p0', 'triangles': QUAD_TRIANGLES, 'texture': 'race0001'}]
        with tempfile.TemporaryDirectory() as out:
            write_prop(out, 'SIGN', {'name': 'SIGN'}, QUAD, QUAD_UVS, parts)
            with open(os.path.join(out, 'props', 'SIGN', 'material.mtl')) as f:
                mtl = f.read()
        self.assertIn('newmtl race0001', mtl)
        self.assertNotIn('map_Kd', mtl)

    def test_placed_props_should_number_their_normals_apart_from_their_vertices(self):
        # a prop without normals placed before one with: the second's faces name its own normals
        flat = [{'object': 'p0', 'triangles': QUAD_TRIANGLES, 'texture': None}]
        normals = np.array([[0, 0, 1]] * 4, dtype=np.float64)
        section = {
            'name': 'Section 1',
            'position': [100, 0, 0],
            'objects': [
                {'props': ['FLAT', None], 'matrix': [1, 0, 0, 0, 1, 0, 0, 0, 1], 'position': [0, 0, 0]},
                {'props': [None, 'LIT'], 'matrix': [0, 1, 0, -1, 0, 0, 0, 0, 1], 'position': [10, 0, 5]},
                {'props': ['FLAT'], 'matrix': [1, 0, 0, 0, 1, 0, 0, 0, 1], 'position': [20, 0, 0]},
            ],
        }
        with tempfile.TemporaryDirectory() as out:
            write_prop(out, 'FLAT', {'name': 'FLAT'}, QUAD, QUAD_UVS, flat)
            write_prop(out, 'LIT', {'name': 'LIT'}, QUAD, QUAD_UVS, flat, normals=normals)
            write_placed_props_obj(out, [section])
            with open(os.path.join(out, 'map.obj')) as f:
                lines = f.read().splitlines()
        vertices = [list(map(float, x.split()[1:4])) for x in lines if x.startswith('v ')]
        normal_count = sum(1 for x in lines if x.startswith('vn '))
        faces = [x.split()[1:] for x in lines if x.startswith('f ')]
        self.assertEqual((len(vertices), normal_count, len(faces)), (12, 4, 6))
        # every corner's normal is one of the file's
        corners = [c.split('/') for f in faces for c in f]
        self.assertTrue(all(len(c) == 2 or 1 <= int(c[2]) <= normal_count for c in corners))
        self.assertEqual(sorted({c[2] for c in corners if len(c) == 3}), ['1', '2', '3', '4'])
        # the dummies placed: the section's position, the turned one's rows
        self.assertEqual(vertices[0], [100, 0, 0])
        self.assertIn([110, 1, 5], vertices)


if __name__ == '__main__':
    unittest.main()
