import math
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

from library import require_file
from library.loader import clear_file_cache
from library.utils import eac_horizon_to_spherical
from library.utils.id import path_to_name

from library.utils.eac_horizon_to_spherical import (
    horizon_archive_kind,
    nfs2_sky,
    nfs2se_sky,
    nfs3_sky,
    nfs4_sky,
    parse_sun_text,
    render_horizon_sky,
    ring_colors,
)
from resources.eac.horizons import (
    parse_nfs2_horizon_settings,
    parse_nfs2se_horizon_settings,
    parse_nfs3_horizon_settings,
    parse_nfs4_sky_settings,
)

SAMPLES = os.path.join(os.path.dirname(__file__), '..', '..', 'samples')
WIDTH, HEIGHT = 1024, 512


def read_sample(name):
    with open(os.path.join(SAMPLES, name)) as f:
        return f.read()


def column(heading_turns):
    """Output column of a heading (turns clockwise from +Z): +Z (0) at the centre"""
    return int(((heading_turns + 0.5) % 1.0) * WIDTH)


def row(elevation):
    return int((0.5 - elevation / math.pi) * HEIGHT)


def strips(heights=(32,) * 8):
    """Strip i: solid red 20 * i + 10, opaque"""
    result = []
    for i, height in enumerate(heights):
        pixels = np.zeros((height, 16, 4))
        pixels[..., 0] = 20 * i + 10
        pixels[..., 3] = 255
        result.append(pixels)
    return result


def solid(value, size=8, alpha=255):
    pixels = np.full((size, size, 4), float(value))
    pixels[..., 3] = alpha
    return pixels


class TestRingColors(unittest.TestCase):
    def test_sun_around_vertex_0_opposite_around_7_8(self):
        colors = ring_colors((255, 0, 0), (0, 0, 255))
        for k in (0, 15, 16):
            self.assertEqual(list(colors[k]), [255, 0, 0])
        np.testing.assert_array_equal(colors[7], colors[8])
        # 7/8 of the way, in 16.16 steps
        self.assertEqual(list(colors[7]), [((255 << 16) - 7 * 255 * 0x2000) >> 16, 0, (7 * 255 * 0x2000) >> 16])
        np.testing.assert_array_equal(colors[1], colors[14])


class TestNfs2SeSky(unittest.TestCase):
    def setUp(self):
        # 3TR02.HRZ: angle 300 degrees, mirror, flat projection 1000, base -750, height 1250, middle 735,
        # pixmap 600..960; no clouds (track 0)
        self.settings = parse_nfs2se_horizon_settings(read_sample('NFS2SE_3TR02.HRZ'))
        self.out = render_horizon_sky(nfs2se_sky(self.settings, strips(), None, 0), WIDTH, HEIGHT).astype(int)

    def test_sector_k_from_heading_angle_plus_k_sixteenths(self):
        rotation = ((300 << 16) // 360) / 65536
        eye = HEIGHT // 2
        for k in range(16):
            strip = k if k < 8 else 15 - k
            self.assertEqual(self.out[eye, column(rotation + (k + 0.5) / 16), 0], 20 * strip + 10, k)

    def test_pixmap_rows_flat_projection(self):
        # 16.16 fractions of the height: 0x10000 // 1250 = 52
        bottom = -750 + 1250 * (600 * 52) / 65536
        top = -750 + 1250 * (32 * ((960 * 52 - 600 * 52) // 32) + 600 * 52) / 65536
        c = column(0.4)
        self.assertEqual(self.out[row(math.atan(bottom / 1000)) - 2, c, 0], self.out[HEIGHT // 2, c, 0])
        above = self.out[row(math.atan(top / 1000)) - 2, c]
        self.assertNotEqual(above[0], self.out[HEIGHT // 2, c, 0])

    def test_sky_and_earth(self):
        c = column(0.4)
        # above the band: the clear colour, the SKY top colour
        self.assertEqual(list(self.out[row(math.radians(60)), c, :3]), [255, 122, 66])
        # just above the base: EARTH base colour
        self.assertEqual(list(self.out[row(math.atan(-740 / 1000)), c, :3]), [132, 117, 115])

    def test_black_horizon(self):
        out = render_horizon_sky(nfs2se_sky(self.settings._replace(black_horizon=1), strips(), None, 0), 64, 32)
        self.assertEqual(out[..., :3].max(), 0)

    def test_clouds_added_overhead(self):
        sky = nfs2se_sky(self.settings, strips(), solid(40), 2)
        out = render_horizon_sky(sky, 64, 32).astype(int)
        self.assertEqual(list(out[0, 10, :3]), [255, 162, 106])

    def test_clouds_alpha_blended_at_half_on_track_7(self):
        sky = nfs2se_sky(self.settings, strips(), solid(40), 7)
        out = render_horizon_sky(sky, 64, 32).astype(int)
        alpha = 0x7F / 255
        expected = [round(c * (1 - alpha) + 40 * alpha) for c in (255, 122, 66)]
        self.assertEqual(list(out[0, 10, :3]), expected)


class TestNfs2Sky(unittest.TestCase):
    def setUp(self):
        # TR02.HRZ (software renderer): angle 300 degrees, mirror, flat projection 1000, base -700, height 1000, pixmap
        # base 40 %, sky colour (56, 80, 131), base colour (45, 72, 94)
        self.settings = parse_nfs2_horizon_settings(read_sample('NFS2_TR02.HRZ'))
        self.out = render_horizon_sky(nfs2_sky(self.settings, strips()), WIDTH, HEIGHT).astype(int)

    def test_sector_k_from_heading_angle_plus_k_sixteenths(self):
        rotation = ((300 << 16) // 360) / 65536
        eye = HEIGHT // 2
        for k in range(16):
            strip = k if k < 8 else 15 - k
            self.assertEqual(self.out[eye, column(rotation + (k + 0.5) / 16), 0], 20 * strip + 10, k)

    def test_strips_stretched_from_the_pixmap_base_to_the_top(self):
        bottom = -700 + 1000 * ((40 << 16) // 100) / 65536
        c = column(0.4)
        strip = self.out[HEIGHT // 2, c, 0]
        self.assertEqual(self.out[row(math.atan(300 / 1000)) + 2, c, 0], strip)
        self.assertEqual(self.out[row(math.atan(bottom / 1000)) - 2, c, 0], strip)
        self.assertEqual(list(self.out[row(math.atan(300 / 1000)) - 2, c, :3]), [56, 80, 131])
        self.assertEqual(list(self.out[row(math.atan(bottom / 1000)) + 2, c, :3]), [45, 72, 94])

    def test_sky_colour_up_to_the_top_base_colour_down_to_the_bottom(self):
        for c in (0, WIDTH // 3, WIDTH - 1):
            self.assertEqual(list(self.out[0, c, :3]), [56, 80, 131])
            self.assertEqual(list(self.out[HEIGHT - 1, c, :3]), [45, 72, 94])

    def test_black_horizon(self):
        out = render_horizon_sky(nfs2_sky(self.settings._replace(black_horizon=1), strips()), 64, 32)
        self.assertEqual(out[..., :3].max(), 0)


class TestNfs3Sky(unittest.TestCase):
    def setUp(self):
        self.settings = parse_nfs3_horizon_settings(read_sample('NFS3_3TR00.HRZ'))

    def test_sector_k_from_heading_k_sixteenths_plus_quarter_minus_angle(self):
        for degrees in (0, 160):
            settings = self.settings._replace(angle_degrees=degrees, cloud_type=0)
            out = render_horizon_sky(nfs3_sky(settings, strips(), None, None, None), WIDTH, HEIGHT).astype(int)
            rotation = ((degrees << 16) // 360) / 65536
            # pixmap from -50 to 150 around the eye, radius 1500
            r = row(math.atan(50 / 1500))
            for k in range(16):
                strip = k if k < 8 else 15 - k
                heading = (k + 0.5) / 16 + 0.25 - rotation - 0.00002
                self.assertEqual(out[r, column(heading), 0], 20 * strip + 10, (degrees, k))

    def test_shorter_strips_end_lower(self):
        settings = self.settings._replace(cloud_type=0)
        out = render_horizon_sky(nfs3_sky(settings, strips((16,) + (32,) * 7), None, None, None), WIDTH, HEIGHT).astype(
            int
        )
        # strip 0 covers -50 .. 50, strip 1 -50 .. 150
        r = row(math.atan(100 / 1500))
        self.assertNotEqual(out[r, column(0.25 + 0.5 / 16), 0], 10)
        self.assertEqual(out[r, column(0.25 + 1.5 / 16), 0], 30)

    def test_clouds_overhead(self):
        settings = self.settings._replace(cloud_variance=0)
        out = render_horizon_sky(nfs3_sky(settings, strips(), solid(100), None, None), 64, 32).astype(int)
        # a uniform brightness keeps (sqrt((235 - 128) / 128) + 1) * 127.5 = 244, vertex colour and alpha:
        # sky top + 100 * (244 / 255) ** 2, saturated
        self.assertEqual(list(out[0, 10, :3]), [120 + 92, 255, 255])

    def test_sun(self):
        settings = self.settings._replace(cloud_type=0)
        sun = solid(200, alpha=255)
        out = render_horizon_sky(nfs3_sky(settings, strips(), None, sun, 'A0 B0 R25'), WIDTH, HEIGHT).astype(int)
        # direction (cos 0, cos 0, sin 0) = (1, 1, 0): +X, 45 degrees up, additive
        self.assertEqual(list(out[row(math.radians(45)), column(0.25), :3]), [255, 255, 255])
        self.assertEqual(list(out[row(math.radians(45)), column(0.75), :3]), [120, 182, 239])


class TestCloudDome(unittest.TestCase):
    def test_the_first_point_of_the_dome_along_each_ray(self):
        # a bumpy dome (the cosine lowered at random points, as the brightness lowers it): the walk over the cells meets
        # the surface where a fine march along the ray first gets to it, also rays going in and out of it
        rng = np.random.default_rng(3)
        xs = np.array([i * 450.0 - 3000 for i in range(13)])
        x, z = np.meshgrid(xs, xs, indexing='ij')
        heights = np.cos(np.hypot(x, z) / 12000 * 2 * math.pi) * 600 + 100 - rng.uniform(0, 400, (13, 13))
        heading = rng.uniform(0, 2 * math.pi, 2000)
        elevation = rng.uniform(-0.5, math.pi / 2, 2000)
        d = np.stack([np.sin(heading) * np.cos(elevation), np.sin(elevation), np.cos(heading) * np.cos(elevation)], -1)
        hits = eac_horizon_to_spherical._dome_hits(xs, xs, heights, d)

        def surface(px, pz):
            gi, gj = (px - xs[0]) / 450, (pz - xs[0]) / 450
            i, j = np.clip(np.floor(gi).astype(int), 0, 11), np.clip(np.floor(gj).astype(int), 0, 11)
            u, v = gi - i, gj - j
            return (
                heights[i, j] * (1 - u) * (1 - v)
                + heights[i + 1, j] * u * (1 - v)
                + heights[i, j + 1] * (1 - u) * v
                + heights[i + 1, j + 1] * u * v
            )

        with np.errstate(divide='ignore'):
            limit = np.minimum(
                np.where(d[:, 0] > 0, xs[-1], xs[0]) / d[:, 0], np.where(d[:, 2] > 0, xs[-1], xs[0]) / d[:, 2]
            )
        t = np.linspace(0, 1, 20001)[None, :] * limit[:, None]
        above = t * d[:, 1:2] - surface(t * d[:, 0:1], t * d[:, 2:3]) >= 0
        marched = np.where(above.any(axis=1), t[np.arange(2000), np.argmax(above, axis=1)], np.nan)
        np.testing.assert_array_equal(np.isnan(hits), np.isnan(marched))
        self.assertGreater((~np.isnan(hits)).sum(), 1000)
        # at the march's first point above the surface or the step before it
        found = ~np.isnan(hits)
        self.assertTrue(np.all(np.abs(hits[found] - marched[found]) <= limit[found] / 20000 + 1e-6))


class TestNfs4Sky(unittest.TestCase):
    def test_sector_k_from_heading_k_sixteenths_minus_angle(self):
        settings = parse_nfs4_sky_settings(read_sample('NFS4_Tr.ini'))._replace(cloudType=0, hrzAngle=0.22)
        out = render_horizon_sky(nfs4_sky(settings, strips(), None, None), WIDTH, HEIGHT).astype(int)
        r = row(math.atan(50 / 1500))
        for k in range(16):
            strip = k if k < 8 else 15 - k
            self.assertEqual(out[r, column((k + 0.5) / 16 - 0.22), 0], 20 * strip + 10, k)

    def test_sun_from_image_text_without_has_sun(self):
        settings = parse_nfs4_sky_settings(read_sample('NFS4_Tr.ini'))._replace(cloudType=0, hasSun=0)
        sun = solid(200)
        out = render_horizon_sky(nfs4_sky(settings, strips(), None, sun, 'A90 B0 R25'), WIDTH, HEIGHT).astype(int)
        # (cos 90, cos 0, sin 90) = (0, 1, 1): +Z, 45 degrees up
        self.assertEqual(list(out[row(math.radians(45)), column(0.0), :3]), [255, 255, 255])
        none = render_horizon_sky(nfs4_sky(settings, strips(), None, sun, None), 64, 32)
        self.assertEqual(len(np.unique(none[2, :, 0])), 1)


class TestNfs4SkyLayers(unittest.TestCase):
    def test_the_band_and_the_clouds_apart_from_the_sky(self):
        settings = parse_nfs4_sky_settings(read_sample('NFS4_Tr.ini'))._replace(cloudType=1, hasSun=0)
        sky = nfs4_sky(settings, strips(), solid(255), None)
        whole = render_horizon_sky(sky, WIDTH, HEIGHT).astype(float)
        layers = render_horizon_sky(sky, WIDTH, HEIGHT, layers=True)
        # the strips are the band, opaque, over nothing in the sky layer
        r = row(math.atan(50 / settings.hrzfRadius))
        band = layers.band[r, column(0.5 / 16 - settings.hrzAngle)].astype(int)
        self.assertEqual(list(band), [10, 0, 0, 255])
        # the earth is the band too: under the strips' bottom
        earth = row(math.atan((settings.hrzBottomYOff + 10) / settings.hrzfRadius))
        self.assertEqual(layers.band[earth, 0, 3], 255)
        self.assertEqual(list(layers.band[row(math.radians(80)), 0]), [0, 0, 0, 0])
        # the clouds overhead: added over the sky, as the whole sky has them
        top = row(math.radians(80))
        clouds = layers.clouds[top, column(0)].astype(float)
        self.assertGreater(clouds[3], 0)
        added = layers.sky[top, column(0), :3] + clouds[:3] * clouds[3] / 255
        np.testing.assert_allclose(np.minimum(added, 255), whole[top, column(0), :3], atol=2)

    def test_a_sun_in_front_of_the_clouds_shows_through_them(self):
        settings = parse_nfs4_sky_settings(read_sample('NFS4_Tr.ini'))._replace(cloudType=1, hasSun=0)
        sky = nfs4_sky(settings, strips(), solid(255), solid(200), 'A90 B0 R25 INFRONT NOADD')
        behind = nfs4_sky(settings, strips(), solid(255), solid(200), 'A90 B0 R25 NOADD')
        at = (row(math.radians(45)), column(0.0))
        layers = render_horizon_sky(sky, WIDTH, HEIGHT, layers=True)
        self.assertGreater(render_horizon_sky(behind, WIDTH, HEIGHT, layers=True).clouds[at][3], 0)
        # the sun in the sky layer (never fogged), the clouds cut where it covers them
        self.assertEqual(list(layers.sky[at][:3]), [200, 200, 200])
        self.assertEqual(layers.clouds[at][3], 0)


class TestSunText(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_sun_text('A200  B45  R25  ROTATE \x00'), (200, 45, 25, True, True, False))
        self.assertEqual(parse_sun_text('A0 B45 R30 INFRONT NOADD'), (0, 45, 30, False, False, True))
        self.assertIsNone(parse_sun_text('A0 B45'))


def _temporary_directory_for_ids() -> tempfile.TemporaryDirectory:
    """A temporary directory whose path can be in a resource id: ids split at the first "__" (`id_to_path`), which a
    random temporary directory name can have"""
    while True:
        directory = tempfile.TemporaryDirectory()
        if '__' not in directory.name:
            return directory
        directory.cleanup()


class TestArchiveKind(unittest.TestCase):
    def test_kinds(self):
        with _temporary_directory_for_ids() as tmp:
            for directory, files in [
                ('GAMEDATA/TRACKS/SE', {'TR020.QFS': None, '3TR02.HRZ': 'NFS2SE_3TR02.HRZ'}),
                # NFS3's settings next to an NFS2 SE archive (the same name): not its sky
                ('GAMEDATA/TRACKS/SE', {'TR030.QFS': None, '3TR03.HRZ': 'NFS3_3TR00.HRZ'}),
                ('GAMEDATA/TRACKS/PC', {'TR020.QFS': None, 'TR02.HRZ': 'NFS2_TR02.HRZ'}),
                ('GameData/Tracks/TRK001', {'TR010.QFS': None, 'TR011.QFS': None, '3TR01.HRZ': 'NFS3_3TR00.HRZ'}),
                ('Data/Tracks/Hometown', {'sky.qfs': None, 'Tr.ini': 'NFS4_Tr.ini'}),
            ]:
                os.makedirs(os.path.join(tmp, directory), exist_ok=True)
                for name, sample in files.items():
                    if sample:
                        shutil.copy(os.path.join(SAMPLES, sample), os.path.join(tmp, directory, name))
                    else:
                        open(os.path.join(tmp, directory, name), 'w').close()
            self.assertEqual(horizon_archive_kind(f'{tmp}/GAMEDATA/TRACKS/SE/TR020.QFS__data'), 'nfs2se')
            self.assertIsNone(horizon_archive_kind(f'{tmp}/GAMEDATA/TRACKS/SE/TR030.QFS'))
            self.assertEqual(horizon_archive_kind(f'{tmp}/GAMEDATA/TRACKS/PC/TR020.QFS'), 'nfs2')
            self.assertEqual(horizon_archive_kind(f'{tmp}/GameData/Tracks/TRK001/TR010.QFS'), 'nfs3')
            self.assertIsNone(horizon_archive_kind(f'{tmp}/GameData/Tracks/TRK001/TR011.QFS'))
            self.assertEqual(horizon_archive_kind(f'{tmp}/Data/Tracks/Hometown/sky.qfs'), 'nfs4')
            self.assertIsNone(horizon_archive_kind(None))


class TestSkyFilesAsInTheirTabs(unittest.TestCase):
    """The settings file of a sky (`EAC_SKY_SETTINGS`) is read as it is in its tab, unsaved edits included, or the one
    picked in the linked files panel"""

    def setUp(self):
        self.tmp = _temporary_directory_for_ids()
        self.addCleanup(self.tmp.cleanup)
        folder = os.path.join(self.tmp.name, 'GAMEDATA', 'TRACKS', 'PC')
        os.makedirs(folder)
        self.archive = os.path.join(folder, 'TR020.QFS')
        open(self.archive, 'w').close()
        self.hrz = os.path.join(folder, 'TR02.HRZ')
        shutil.copy(os.path.join(SAMPLES, 'NFS2_TR02.HRZ'), self.hrz)
        self.id = path_to_name(self.archive)
        self.addCleanup(clear_file_cache, self.hrz)

    def _settings_drawn(self):
        """The settings `serialize_horizon_sky` draws the sky of"""
        drawn = []
        with (
            mock.patch.object(eac_horizon_to_spherical, 'nfs2_sky', side_effect=lambda s, _: drawn.append(s)),
            mock.patch.object(eac_horizon_to_spherical, 'render_horizon_sky'),
            mock.patch.object(eac_horizon_to_spherical, 'save_spherical'),
        ):
            eac_horizon_to_spherical.serialize_horizon_sky([], self.tmp.name, self.id)
        return drawn[0]

    def test_an_unsaved_edit_of_the_settings(self):
        _, _, data = require_file(self.hrz)
        data['text'] = data['text'].replace('1500,', '1700,', 1)
        self.assertEqual(self._settings_drawn().radius, 1700)

    def test_the_settings_file_picked(self):
        from library.utils.eac_horizon_to_spherical import EAC_SKY_SETTINGS

        other = os.path.join(self.tmp.name, 'OTHER.HRZ')
        with open(os.path.join(SAMPLES, 'NFS2_TR02.HRZ')) as f:
            text = f.read()
        with open(other, 'w') as f:
            f.write(text.replace('1500,', '1200,', 1))
        self.addCleanup(clear_file_cache, other)
        EAC_SKY_SETTINGS.pick(self.id, other)
        self.addCleanup(EAC_SKY_SETTINGS.pick, self.id, None)
        self.assertEqual(self._settings_drawn().radius, 1200)


if __name__ == '__main__':
    unittest.main()
