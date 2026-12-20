import time
import unittest
from collections import deque
from unittest.mock import patch
import numpy as np
import engine
import preview
import neural
import retime


class V5(unittest.TestCase):
    def test_edge_direction(self):
        # Repeated/mirrored borders would have flat or reversed gradients.
        ramp = np.broadcast_to(np.arange(200, dtype=np.float32), (132, 200)).copy()
        for shift in (-9, 9):
            m = np.array([[1.0, 0.0, shift], [0.0, 1.0, 0.0]])
            out = engine.warp(ramp, m, [200, 132])
            self.assertTrue((np.diff(out, axis=1) > 0.35).all())
            np.testing.assert_allclose(out[:, 99], 99 - shift, atol=0.01)

    def test_bounded_orbit(self):
        t = np.arange(200)
        x = 213 + 75 * np.cos(t / 20)
        rows = np.c_[
            x,
            365 + 15 * np.sin(t / 16),
            0.03 * np.sin(t / 23),
            0.03 * np.cos(t / 33),
            t * 0 + 1,
        ]
        for profile in ("商品环绕", "盒装防抖"):
            m, z = engine.transforms(
                rows,
                [450, 800],
                60,
                100,
                70,
                100,
                130,
                True,
                True,
                True,
                True,
                True,
                profile,
            )
            self.assertLessEqual(z, 1.3)
            for a in m:
                maps = engine.edge_maps(a, 450, 800)
                if maps is None:
                    continue
                self.assertEqual(profile, "商品环绕")
                self.assertTrue(np.all(np.diff(maps[0], axis=1) > 0))
                self.assertTrue(np.all(np.diff(maps[1], axis=0) > 0))

    def test_pan(self):
        t = np.arange(120)
        rows = np.c_[320 + 10 * np.sin(t), 180 + 5 * np.cos(t), 0 * t, 0 * t, 0 * t + 1]
        a, _ = engine.transforms(rows, [640, 360], 30, keep=100, crop=False)
        b, _ = engine.transforms(
            rows, [640, 360], 30, keep=100, profile="横移跟拍", crop=False
        )
        np.testing.assert_allclose(a[:, 0, 2] * 0.24, b[:, 0, 2], atol=1e-6)
        np.testing.assert_allclose(a[:, 1, 2], b[:, 1, 2])

    def test_preview_clock(self):
        p = preview.Preview.__new__(preview.Preview)
        p.primed = True
        p.pending = deque([(1, i) for i in range(10)])
        p.offset = 0
        p.t0 = None
        self.assertEqual(p.take_due(), (1, 0))
        p.t0 = time.perf_counter()
        self.assertIsNone(p.take_due())
        with patch("preview.time.perf_counter", return_value=p.t0 + 0.1):
            self.assertIn(p.take_due()[1], (5, 6))

    def test_vulkan_unavailable(self):
        calls = []

        def start(self, gpu):
            calls.append(gpu)
            if gpu:
                raise RuntimeError("Unavailable")
            self.backend = "CPU"

        with patch.object(neural.Neural, "start", start), patch("neural.ensure"):
            n = neural.Neural(160, 96, retime.Optical(160, 96), backend="auto")
        self.assertEqual(calls, [True, False])
        self.assertEqual(n.backend, "CPU")
        self.assertTrue(n.gpu_failed)

    def test_quick_graph(self):
        if not all((neural.ROOT / f).exists() for f in neural.FILES):
            self.skipTest("RIFE weights not cached")
        image = np.zeros((160, 96, 3), np.uint8)
        image[40:90, 18:60] = 255
        n = neural.Neural(96, 160, retime.Optical(96, 160), fast=True)
        try:
            out = n.mix(image, np.roll(image, 6, axis=1), 0.5, 0)
            self.assertEqual(n.count, 1, n.reason)
            self.assertAlmostEqual(
                np.where(out[:, :, 1] > 128)[1].mean(), 41.5, delta=2.1
            )
            if n.backend == "Vulkan" and n.choice == "auto":
                n.pipe.send(None)
                n.proc.join(5)
                n.mix(image, image, 0.5, 1)
                self.assertEqual(n.backend, "CPU")
                self.assertEqual(n.count, 2)
        finally:
            n.close()
