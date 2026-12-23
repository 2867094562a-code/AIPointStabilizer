import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import cv2 as cv
import numpy as np

import engine
from subjects import candidates


class BoxTests(unittest.TestCase):
    @staticmethod
    def frame(i, hidden=False):
        f = np.full((160, 256, 3), 40, np.uint8)
        if not hidden:
            x = 55 + i * 2
            cv.rectangle(f, (x, 54), (x + 44 + i // 2, 105), (145, 25, 211), -1)
            cv.circle(f, (x + 18, 74), 5, (235, 235, 235), -1)
        # Unrelated object of the same color.
        cv.rectangle(f, (193, 51), (230, 109), (145, 25, 211), -1)
        return f

    def test_local_choices(self):
        items = candidates(self.frame(0))
        self.assertTrue(items)
        self.assertFalse(candidates(np.zeros((120, 160, 3), np.uint8)))
        for item in items:
            x, y, w, h = item["box"]
            self.assertTrue(0 <= x < x + w <= 1.00001 and 0 <= y < y + h <= 1.00001)

    def test_recover_region(self):
        with tempfile.TemporaryDirectory() as parent:
            path = str(Path(parent) / "moving.avi")
            writer = cv.VideoWriter(
                path, cv.VideoWriter_fourcc(*"MJPG"), 30, (256, 160)
            )
            for i in range(32):
                writer.write(self.frame(i, 12 <= i <= 15))
            writer.release()
            with patch.object(engine, "model", side_effect=OSError):
                rows, _ = engine.track(
                    path, [], [58 / 256, 46 / 160, 60 / 256, 66 / 160], anchor=5
                )
            self.assertEqual(rows.shape, (32, 7))
            np.testing.assert_allclose(rows[5, :2], [88, 79], atol=0.01)
            self.assertLess(rows[14, 4], 0.35)
            self.assertGreater(rows[-1, 4], 0.35)
            self.assertGreater(rows[-1, 5], 1.11)
            self.assertLess(np.max(np.abs(rows[:, 0] - (77 + 2.25 * np.arange(32)))), 6)


if __name__ == "__main__":
    unittest.main()
