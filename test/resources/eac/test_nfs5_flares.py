import os
import unittest

from library import require_file
from resources.eac.maps.nfs5 import Nfs5Flares
from serializers.geometries import nfs5_track_flares_json

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')


class TestNfs5Flares(unittest.TestCase):
    """NFS5's `GameData/Render/flare.dat` (`Nfs5Flares`, the game's file) and the flares the track viewer draws"""

    def setUp(self):
        self.path = os.path.join(SAMPLES, 'nfs5', 'flare.dat')
        _, self.block, self.data = require_file(self.path)

    def test_reads_the_records_and_writes_them_back_byte_exact(self):
        self.assertIsInstance(self.block, Nfs5Flares)
        self.assertEqual(len(self.data['flares']), 39)
        stry = next(f for f in self.data['flares'] if f['tag'][::-1] == 'stry')
        self.assertEqual([t[::-1] for t in stry['textures']], ['GLAR', 'GLAR'])
        self.assertEqual(stry['colors'][0], 0x6FFFFFFF)
        self.assertAlmostEqual(stry['sizes'][1], 73.846, places=3)
        with open(self.path, 'rb') as f:
            self.assertEqual(self.block.pack(self.data), f.read())

    def test_the_viewers_flares_layers_colours_and_sizes(self):
        flares = nfs5_track_flares_json(self.data['flares'], {'stry', 'wrna', 'arwb', 'none'})
        self.assertEqual(set(flares), {'stry', 'wrna', 'arwb'})
        stry = flares['stry']
        self.assertEqual([layer['image'] for layer in stry['layers']], ['GLAR', 'GLAR'])
        # 0xAARRGGBB as [r, g, b, a] 0..1, the side in metres (0.1 m units)
        self.assertEqual(stry['layers'][0]['color'], [1.0, 1.0, 1.0, 0x6F / 255])
        self.assertAlmostEqual(stry['layers'][1]['size'], 7.3846, places=3)
        # a `null` layer is not drawn; the arrows blink one after the other
        self.assertEqual([layer['image'] for layer in flares['wrna']['layers']], ['GLAR'])
        self.assertEqual(
            (flares['arwb']['phase'], flares['arwb']['on_ticks'], flares['arwb']['off_ticks']), (40, 21, 50)
        )
        self.assertEqual(stry['flags'], 4)


if __name__ == '__main__':
    unittest.main()
