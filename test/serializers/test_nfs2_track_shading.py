import json
import os
import tempfile
import unittest

from library import require_file
from serializers import get_serializer
from serializers.misc.nfs2_track_shading import (
    nfs2_polygon_corner_colors,
    nfs2_slot_greys,
    nfs2_texture_kind,
    nfs2_track_fog,
    nfs2_track_number,
)

TRK = 'test/samples/NFS2_TR02_CUT.TRK'


class TestNfs2TrackShading(unittest.TestCase):
    def test_corner_shades_are_greys_of_3_bit_fields_by_slot(self):
        # slot k: bits 4 + 3k, grey s x 0x18 + 0x32 (nfs2sea.exe R3dfx_PolyQuad 0x42b6b0); bits 0..3 not read
        value = (0 << 4) | (1 << 7) | (5 << 10) | (7 << 13) | 0xF
        self.assertEqual(nfs2_slot_greys(value), [50, 74, 170, 218])
        # vertex j is slot j ^ 1 (slots [v1, v0, v3, v2])
        greys = [round(c[0] * 255) for c in nfs2_polygon_corner_colors(value)]
        self.assertEqual(greys, [74, 50, 218, 170])
        # NFS2's polygons (0xffff) and the unshaded ones: every corner 218
        self.assertEqual(nfs2_slot_greys(0xFFFF), [218] * 4)

    def test_fog_of_the_track_number(self):
        self.assertEqual(nfs2_track_number('TR04'), 4)
        self.assertEqual(nfs2_track_number('NFS2_TR02_CUT'), 2)
        self.assertIsNone(nfs2_track_number('MAIN'))
        fog = nfs2_track_fog(4)
        self.assertEqual(fog['color'], [0x84, 0x82, 0x84])
        # 20 tables, 0.002 .. 0.021 per metre (Hrz_SetTrackFog 0x42cd64: 0.002, 0.022)
        self.assertEqual(len(fog['densities']), 20)
        self.assertAlmostEqual(fog['densities'][0], 0.002)
        self.assertAlmostEqual(fog['densities'][14], 0.016)
        # the zone of TR04's slices 606..752 (FUN_00429170)
        self.assertIn([606, 752, [0x82, 0x84, 0x90], 14], fog['zones'])
        self.assertEqual(fog['band_depth'], 100)
        # TR00: its earth and strips unfogged; tracks without a case of their own: the default
        self.assertEqual(nfs2_track_fog(0)['band_depth'], 0)
        self.assertEqual(nfs2_track_fog(3)['color'], [0x84, 0x82, 0x84])
        self.assertEqual(nfs2_track_fog(3)['zones'], [])
        self.assertAlmostEqual(nfs2_track_fog(None)['densities'][0], 0.003)

    def test_32_bit_images_are_blended_the_keyed_ones_marked(self):
        self.assertEqual(nfs2_texture_kind('32Bit color format bitmap'), 'translucent')
        self.assertIsNone(nfs2_texture_kind('16Bit_0565 color format bitmap'))
        # a 16-bit image with texels of the colour key 0x7c0 (read as transparent RGBA: TR04's half palms, fences)
        self.assertEqual(nfs2_texture_kind('16Bit_0565 color format bitmap', [0, 0x08180EFF]), 'keyed')
        self.assertIsNone(nfs2_texture_kind('16Bit_0565 color format bitmap', [0x08180EFF, 0xFFFFFFFF]))

    def test_chunk_export_writes_the_shading_and_corner_colours(self):
        name, block, data = require_file(TRK)
        serializer = get_serializer(block, data)
        with tempfile.TemporaryDirectory() as path:
            result = serializer.serialize_chunks(data, path, name, block, [0])
            shading_path = next(f for f in result['files'] if f.endswith('track_shading.json'))
            with open(shading_path) as f:
                shading = json.load(f)
            self.assertEqual(shading['gamma'], 1.5)
            self.assertEqual(shading['alpha_reference'], 16)
            self.assertEqual(shading['fog']['color'], [0xCC, 0x61, 0x34])
            self.assertEqual(len(shading['slices']), 24)
            # no HRZ next to the sample
            self.assertIsNone(shading['sky'])
            obj = next(f for f in result['chunks'][0]['files'] if f.endswith('.obj'))
            with open(obj) as f:
                colors = {tuple(line.split()[4:7]) for line in f if line.startswith('v ')}
            # NFS2's polygons have no shades (0xffff): every corner 218
            self.assertEqual(colors, {('0.8549', '0.8549', '0.8549')})
            self.assertTrue(os.path.isfile(shading_path))
