import unittest
import numpy as np
from retime import clock, should_mix
import preview, engine
from shape_track import blur


class TestLive(unittest.TestCase):
    def test_preview_audio_clock(self):
        dst, src = clock(0.1, 0.45, [0.5, 1, 1.7, 1, 0.5])
        samples = np.arange(16000, dtype=float) / 16000
        data = preview.pcm_window(samples, "", dst, src, 0, dst[-1])
        self.assertAlmostEqual(data[0] / 32767, 0.1, places=3)
        self.assertAlmostEqual(data[-1] / 32767, 0.45, places=3)
        self.assertAlmostEqual(
            data[len(data) // 2] / 32767, np.interp(dst[-1] / 2, dst, src), places=3
        )

    def test_methods(self):
        self.assertFalse(should_mix(0.5, 30, "采样", True))
        self.assertFalse(should_mix(0.5, 60, "光流", True))
        self.assertTrue(should_mix(0.5, 60, "RIFE", False))

    def test_crop_does_not_snap(self):
        t = np.arange(181)
        x = 225 - 93 * np.exp(-(((t - 89) / 9) ** 2))
        a = np.c_[x, 0 * t + 320, 0 * t, 0 * t, 0 * t + 1]
        ms, _ = engine.transforms(
            a, [450, 800], 60, 100, zoom=130, lock=True, product=True
        )
        pos = np.einsum("nij,nj->ni", ms, np.c_[a[:, :2], np.ones(len(a))])
        self.assertLess(abs(np.diff(pos[:, 0])).max(), 1.8)

    def test_depth_and_roll(self):
        t = np.arange(240)
        r = np.c_[
            0 * t + 225,
            0 * t + 400,
            0.002 * t + 0.023 * np.sin(0.4 * t),
            0.0005 * t + 0.035 * np.sin(0.6 * t),
            t * 0 + 1,
        ]
        m, z = engine.transforms(
            r, [450, 800], 60, 100, lock=True, product=True, rotate=True, scale=True
        )
        depth = r[:, 3] + np.log(np.linalg.norm(m[:, 0, :2], axis=1) / z)
        rotation = r[:, 2] + np.arctan2(m[:, 1, 0], m[:, 0, 0])
        self.assertLess(np.std(depth - blur(depth, 5)), 0.002)
        self.assertLess(np.std(rotation - blur(rotation, 5)), 0.002)
        self.assertGreater(rotation[-1] - rotation[0], 0.35)
