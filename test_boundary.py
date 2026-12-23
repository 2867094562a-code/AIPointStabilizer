"""Trim boundaries, including slow motion and exact half-frame ties."""

import tempfile
import time
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

import engine
import preview
import retime
import rhythm
import studio


class Boundary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = str(Path(tmp.name) / "source.mp4")
        self.out = str(Path(tmp.name) / "output.mp4")
        w = cv.VideoWriter(self.src, cv.VideoWriter_fourcc(*"mp4v"), 30, (160, 96))
        self.assertTrue(w.isOpened())
        for i in range(12):
            # Keep only [3, 7). Red belongs to the discarded footage.
            color = (0, (i - 2) * 50, 0) if 3 <= i < 7 else (0, 0, 255)
            w.write(np.full((96, 160, 3), color, np.uint8))
        w.release()

    def test_export_never_reads_past_out_point(self):
        for method in ("采样", "光流"):
            with self.subTest(method=method):
                n, count = retime.render(
                    self.src,
                    self.out,
                    np.eye(3)[None, :2],
                    [160, 96],
                    3 / 30,
                    7 / 30,
                    [0.5] * 5,
                    sound=False,
                    method=method,
                )
                self.assertEqual(n, 16)
                cap = cv.VideoCapture(self.out)
                try:
                    red = [int(cap.read()[1][40, 40, 2]) for _ in range(n)]
                finally:
                    cap.release()
                self.assertLess(max(red), 10, red)
                self.assertEqual(count, 9 if method == "光流" else 0)

    def test_preview_nearest_index_and_color_agree(self):
        p = preview.Preview(self.src, 12, 30, 160, 96)
        try:
            dst, src = retime.clock(3 / 30, 7 / 30, [0.5] * 5)
            for frame, target in [(15, 6), (2, 4), (6, 5), (0, 3)]:
                with self.subTest(frame=frame):
                    p.submit(dst, src, frame / 60, "采样", None, None, "", False, False)
                    until = time.monotonic() + 3
                    while not p.primed and time.monotonic() < until:
                        time.sleep(0.005)
                    self.assertTrue(p.primed)
                    _, actual, index, raw, after, _ = p.take_due()
                    self.assertEqual((actual, index), (frame, target))
                    for f in (raw, after):
                        self.assertAlmostEqual(
                            int(f[40, 40, 1]), (target - 2) * 50, delta=10
                        )
        finally:
            p.close()
            p.worker.join(timeout=5)
        self.assertFalse(p.folder.exists())

    def test_trail_uses_individual_frame_matrices(self):
        points = np.array([[15, 5], [25, 10], [35, 20]])
        ms = np.repeat(np.eye(3)[None, :2], len(points), axis=0)
        ms[:, :, 2] = points[0] - points
        np.testing.assert_array_equal(engine.trail_points(points, None), points)
        np.testing.assert_array_equal(engine.trail_points(points, ms), [[15, 5]] * 3)

    def test_no_leftover_demo_audio(self):
        folder = Path(self.src).parent
        pcm = preview.audio_proxy(rhythm.DEMO, 8, folder)
        self.assertEqual(len(pcm), 8 * 16000)
        self.assertFalse((folder / "loop.raw").exists())
        self.assertEqual(studio.stamp(59.999), "01:00.00")

    def test_original_audio_excludes_trimmed_samples(self):
        dst, src = retime.clock(0.25, 0.5, [0.5] * 5)
        x = np.ones(16000, dtype=float)
        x[4000:8000] = 0
        self.assertFalse(preview.pcm_window(x, "", dst, src, 0, 0.5).any())
