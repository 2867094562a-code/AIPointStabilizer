import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

import engine as e


class Test(unittest.TestCase):
    def test_motion(self):
        with tempfile.TemporaryDirectory() as d:
            src = str(Path(d) / "src.mp4")
            out = str(Path(d) / "out.mp4")
            a = np.random.default_rng(8).integers(0, 255, (360, 640, 3), dtype=np.uint8)
            a = cv.GaussianBlur(a, (5, 5), 1)
            cv.rectangle(a, (260, 120), (380, 240), (0, 120, 255), 5)
            cv.putText(a, "AI", (285, 205), 0, 2, (255, 255, 255), 6)
            writer = cv.VideoWriter(src, cv.VideoWriter_fourcc(*"mp4v"), 30, (640, 360))
            moves = np.rint(np.sin(np.arange(60) * 1.7) * 8)
            for dx in moves:
                writer.write(np.roll(a, int(dx), axis=1))
            writer.release()
            for pts, box in [
                ([], None),
                ([[0.5, 0.5]], None),
                ([[0.3, 0.4], [0.7, 0.5], [0.65, 0.7]], None),
                ([], [260 / 640, 120 / 360, 120 / 640, 120 / 360]),
            ]:
                rows, size = e.track(src, pts, box)
                m, z = e.transforms(rows, size, 30, 100, lock=True)
                err = np.median(abs(rows[:, 0] - rows[0, 0] - moves))
                print(len(pts), bool(box), "median px", err, "crop", z)
                self.assertLess(err, 4 if box else 1)
                if len(pts) == 3:
                    e.export(src, out, m, size)
                    self.assertEqual(e.probe(out), (60, 30, 640, 360))
                    r, _ = e.track(out, [], None)
                    self.assertLess(np.std(r[:, 0]), 0.6)


if __name__ == "__main__":
    unittest.main()
