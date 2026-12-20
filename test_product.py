import unittest
from pathlib import Path
import numpy as np
import cv2 as cv
import engine, retime, rhythm, neural, product
from unittest.mock import patch


class TestProduct(unittest.TestCase):
    def test_center(self):
        rows = np.array(
            [[40, 70, 0, 0, 1], [52, 78, 0, 0, 1], [60, 80, 0, 0, 1]], float
        )
        mat, z = engine.transforms(
            rows, [100, 150], 30, 100, zoom=145, lock=True, rotate=False, product=True
        )
        actual = np.einsum("ijk,ik->ij", mat, np.c_[rows[:, :2], np.ones(len(rows))])
        self.assertTrue(np.allclose(actual, [50, 75]))

    def test_landmark(self):
        frame = np.zeros((150, 100, 3), np.uint8)
        cv.circle(frame, (48, 75), 23, (0, 0, 235), -1)
        c = product.Landmark(frame, (20, 45, 60, 60))
        xy, _ = c.refine(np.roll(frame, 5, axis=1), c.center, None, 0.7)
        self.assertGreater(xy[0], 52)

    def test_beat(self):
        b = rhythm.detect(rhythm.DEMO, 10)
        v, actual, goal = rhythm.align(0.7, 5, 2.9, [1.5, 1, 0.5, 1, 1.5], b)
        self.assertLess(max(abs(actual - goal)), 1 / 60)
        self.assertEqual(len(retime.mapping(0.7, 5, v)), 300)

    def test_fallback(self):
        with patch("neural.ensure", side_effect=OSError()):
            flow = neural.Neural(96, 128, retime.Optical(96, 128))
        img = np.zeros((128, 96, 3), np.uint8)
        self.assertEqual(flow.mix(img, img, 0.5, 1).shape, img.shape)
        self.assertIn("光流", flow.reason)

    def test_worker_exit(self):
        if not all((neural.ROOT / f).exists() for f in neural.FILES):
            self.skipTest("未缓存 RIFE")
        f = neural.Neural(160, 96, retime.Optical(160, 96), backend="cpu")
        try:
            a = np.zeros((96, 160, 3), np.uint8)
            cv.rectangle(a, (40, 20), (90, 60), (255, 255, 255), -1)
            b = np.roll(a, 8, axis=1)
            center = f.mix(a, b, 0.5, 0)
            self.assertEqual(f.count, 1, f.reason)
            self.assertAlmostEqual(
                np.where(center[:, :, 1] > 125)[1].mean(), 69, delta=2
            )
            f.pipe.send(None)
            f.proc.join(5)
            self.assertEqual(f.mix(a, b, 0.5, 1).shape, a.shape)
            self.assertIn("光流", f.reason)
        finally:
            f.close()
