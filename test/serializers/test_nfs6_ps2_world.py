import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np

from library import require_file
from serializers.geometries import nfs6_ps2_lighting_vectors, nfs6_ps2_pack_contents
from serializers.misc.nfs6_ps2_world import (
    NFS6_PS2_DEFAULT_LIGHTING,
    NFS6_PS2_SPECULAR_TEXTURE,
    nfs6_ps2_part_passes,
    write_nfs6_ps2_props,
)
from serializers.misc.world_props import read_prop_obj

GLOBALB_SAMPLE = os.path.join(os.path.dirname(__file__), '..', 'samples', 'nfs6_ps2_cars', 'GLOBAL', 'GLOBALB.BUN')

ROAD_TEXTURE = 0x11111111
OTHER_TEXTURE = 0x22222222


def _texture(name_hash: int) -> tuple:
    info = {
        'name_hash': name_hash,
        'alpha_blend': 0x0A,
        'alpha_fix': 0,
        'vertex_lit_env': 1,
        'no_alpha_test': 0,
        'repeat': 3,
        'drawn_late': 0,
    }
    return info, b''


class TestNfs6Ps2WorldPasses(unittest.TestCase):
    """The VU1 passes of the PS2 track viewer's meshes (serializers/misc/nfs6_ps2_world.py): parts split by texture and
    passes, the game normals written for them, their lighting material's race vectors"""

    @classmethod
    def setUpClass(cls):
        _, _, data = require_file(GLOBALB_SAMPLE)
        cls.materials = nfs6_ps2_pack_contents([data])[1]

    def _world(self) -> SimpleNamespace:
        # a mesh of 2 quads: the first drawn with the specular pass, the second with none, a third triangle with the
        # environment map pass, all of one texture but the last
        mesh = SimpleNamespace(
            mesh_id=0x1234,
            name='RD_TEST',
            vertices=np.array([[x, y, 0.0] for x in range(3) for y in range(3)], dtype=np.float64),
            uvs=np.array([[0.0, 0.0]] * 9),
            colors=[0x80808080] * 9,
            normals=[(0, 0, 127)] * 6 + [None] * 3,
            draw_groups=[
                {'texture_id': ROAD_TEXTURE, 'vu_flags': 0x4041, 'material_hash': None},
                {'texture_id': ROAD_TEXTURE, 'vu_flags': 0x0, 'material_hash': None},
                {'texture_id': OTHER_TEXTURE, 'vu_flags': 0x4100, 'material_hash': NFS6_PS2_DEFAULT_LIGHTING},
            ],
            vertex_groups=[0, 0, 0, 1, 1, 1, 2, 2, 2],
            triangles=[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        )
        mesh.parts = [(ROAD_TEXTURE, [[0, 1, 2], [3, 4, 5]]), (OTHER_TEXTURE, [[6, 7, 8]])]
        return SimpleNamespace(
            meshes={mesh.mesh_id: mesh},
            textures={
                ROAD_TEXTURE: _texture(ROAD_TEXTURE),
                OTHER_TEXTURE: _texture(OTHER_TEXTURE),
                NFS6_PS2_SPECULAR_TEXTURE: _texture(NFS6_PS2_SPECULAR_TEXTURE),
            },
            animations={},
            lighting_materials=self.materials,
            default_vertex_color=0x80808080,
            road_part_prefixes=('RD_', 'RDDRT_', 'TRN_DRV', 'LI_RD_'),
        )

    def test_passes_should_take_the_race_vectors_of_the_material_or_default(self):
        world = self._world()
        self.assertIsNone(nfs6_ps2_part_passes(world, 0x4001, None))
        passes = nfs6_ps2_part_passes(world, 0x4041, 0x12345678)
        default = self.materials[NFS6_PS2_DEFAULT_LIGHTING]
        self.assertEqual(passes['vectors'], [round(float(x), 6) for x in nfs6_ps2_lighting_vectors(default['race'])])
        self.assertEqual((passes['specular'], passes['environment']), (True, False))
        self.assertEqual(passes['specular_texture'], f'{NFS6_PS2_SPECULAR_TEXTURE:08x}')
        environment = nfs6_ps2_part_passes(world, 0x4100, NFS6_PS2_DEFAULT_LIGHTING)
        self.assertEqual((environment['specular'], environment['environment']), (False, True))
        self.assertNotIn('specular_texture', environment)
        # no lighting materials read: no passes drawn
        world.lighting_materials = {}
        self.assertIsNone(nfs6_ps2_part_passes(world, 0x4041, None))

    def test_props_should_split_parts_by_passes_and_write_the_normals(self):
        world = self._world()
        with tempfile.TemporaryDirectory() as out:
            files = write_nfs6_ps2_props(world, out, ['RD_TEST'])
            with open(next(f for f in files if f.endswith('model.json'))) as f:
                mesh = json.load(f)
            # a mesh of the road surface
            self.assertEqual((mesh['key'], mesh['road']), ('00001234', True))
            parts = mesh['parts']
            self.assertEqual([p['texture'] for p in parts], [f'{ROAD_TEXTURE:08x}'] * 2 + [f'{OTHER_TEXTURE:08x}'])
            self.assertEqual(
                [(p.get('ps2') or {}).get('specular') for p in parts],
                [True, None, False],
            )
            self.assertTrue(parts[2]['ps2']['environment'])
            positions, colors, _, normals, objects = read_prop_obj(next(f for f in files if f.endswith('.obj')))
            self.assertEqual([o[0] for o in objects], [p['object'] for p in parts])
            # the signed bytes / 127, a vertex without one 0
            self.assertEqual(normals[0].tolist(), [0.0, 0.0, 1.0])
            self.assertEqual(normals[8].tolist(), [0.0, 0.0, 0.0])
            # the colours as stored: RGB / 255 in the OBJ, the alpha (0x80, the GS's 1.0) in model.json
            self.assertAlmostEqual(colors[0][0], 0x80 / 255, places=4)
            self.assertEqual(mesh['vertex_alpha'], 0x80)


if __name__ == '__main__':
    unittest.main()
