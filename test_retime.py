import tempfile, unittest
from pathlib import Path
import numpy as np
from engine import cv, probe
from retime import render, mapping


class RetimeTest(unittest.TestCase):
    def test_curve(self):
        self.assertEqual(len(mapping(0, 1, [0.5] * 5)), 120)
        self.assertTrue(np.all(np.diff(mapping(1, 3, [1, 1.5, 0.5, 1, 2])) > 0))
        with self.assertRaises(ValueError):
            mapping(2, 1, [1] * 5)

    def test_interpolation(self):
        with tempfile.TemporaryDirectory() as root:
            src = str(Path(root) / "source.mp4")
            out = str(Path(root) / "out.mp4")
            v = cv.VideoWriter(src, cv.VideoWriter_fourcc(*"mp4v"), 30, (320, 180))
            for i in range(30):
                f = np.zeros((180, 320, 3), np.uint8)
                cv.circle(f, (50 + 4 * i, 90), 18, (255, 255, 255), -1)
                v.write(f)
            v.release()
            n, interpolated = render(
                src,
                out,
                np.repeat(np.eye(3)[None, :2], 30, axis=0),
                [320, 180],
                0,
                1,
                [1] * 5,
            )
            self.assertEqual((n, interpolated), (60, 29))
            self.assertEqual(probe(out), (60, 60, 320, 180))
            cap = cv.VideoCapture(out)
            cap.set(1, 15)
            ok, f = cap.read()
            cap.release()
            self.assertTrue(ok)
            self.assertAlmostEqual(
                float(np.where(f[:, :, 0] > 125)[1].mean()), 80, delta=1.5
            )
