"""Regression fixtures for dark pans, impact recovery and scale ambiguity."""

import unittest
import numpy as np

import batch
import engine
from boxtrack import BoxTracker
from presets import PROFILES
from stabilize import trend, recommend


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.size = [450, 800]
        self.time = np.arange(240) / 60
        self.rows = np.zeros((240, 5))
        self.rows[:, :2] = [225, 400]
        self.rows[:, 4] = 1

    def test_linear_motion_at_trim_boundaries(self):
        for n in (1, 2, 4, 240):
            path = np.arange(n)[:, None] * [3, -1, 0.001]
            np.testing.assert_allclose(trend(path, 19.5), path, atol=1e-8)
        self.rows[:, 0] += 80 * self.time
        self.assertEqual(recommend(self.rows, self.size, 60)[0], "横移跟拍")
        m, z = engine.transforms(
            self.rows,
            self.size,
            60,
            *PROFILES["急抖修复"],
            profile="急抖修复",
            crop=False,
        )
        np.testing.assert_allclose(m[:, :, 2], 0, atol=1e-7)

    def test_impact_pan_and_crop(self):
        r = self.rows
        r[:, 0] += 35 * self.time + 38 * np.exp(-(((self.time - 0.68) / 0.054) ** 2))
        r[:, 1] -= 29 * np.exp(-(((self.time - 0.68) / 0.053) ** 2))
        name, _ = recommend(r, self.size, 60)
        self.assertEqual(name, "急抖修复")
        m, z = engine.transforms(r, self.size, 60, *PROFILES[name], profile=name)
        self.assertLessEqual(z, 1.19)
        np.testing.assert_allclose(m[:, 0, 0], z)
        self.assertTrue(all(engine.edge_maps(x, *self.size) is None for x in m))
        pos = engine.trail_points(r[:, :2], m)
        self.assertLess(np.linalg.norm(np.diff(pos, axis=0), axis=1).max(), 2.5)
        self.assertGreater(pos[-1, 0] - pos[0, 0], 125)

    def test_dark_pan_not_static(self):
        rng = np.random.default_rng(16)
        gray = np.zeros((400, 240), np.uint8)
        gray[100:120] = rng.integers(10, 255, (20, 240), dtype=np.uint8)
        frame = np.repeat(gray[:, :, None], 3, axis=2)
        point = np.array([115.0, 175.0])
        box = BoxTracker(frame, gray, point, np.array([54.0, 50.0]), None)
        for _ in range(18):
            box.moving_object(np.roll(gray, 12, axis=1), point)
        self.assertEqual(box.still_frames, 0)
        for _ in range(14):
            box.moving_object(gray, point)
        self.assertEqual(box.still_frames, 14)

    def test_shear_is_not_zoom(self):
        p = np.array(
            [(x, y) for x in range(-20, 21, 10) for y in range(-16, 17, 8)], float
        )
        for factors, expected in [
            ([1.045, 1], 0),
            ([1.02, 1.02], np.log(1.02)),
            ([0.98, 0.98], np.log(0.98)),
        ]:
            q = p * factors + [5, 7]
            m, _ = engine.fit(p, q)
            self.assertAlmostEqual(engine.box_depth(p, q, m), expected, places=5)
        self.assertIsNone(engine.box_depth(p[:3], q[:3], m))

    def test_zoom_with_intentional_push(self):
        r = self.rows
        push = 0.055 * self.time
        r[:, 3] = push + 0.022 * np.sin(2 * np.pi * 3 * self.time)
        name, _ = recommend(r, self.size, 60)
        self.assertEqual(name, "推拉防抖")
        m, z = engine.transforms(r, self.size, 60, *PROFILES[name], profile=name)
        self.assertLess(
            np.std((r[:, 3] + np.log(m[:, 0, 0] / z) - push)[24:-24]), 0.002
        )
        r[:, 3] = 0
        r[:, 1] += 6 * np.sin(self.time * 2 * np.pi * 1.6)
        self.assertEqual(recommend(r, self.size, 60)[0], "云台步行")
        r[:, 4] = 0.15
        self.assertIsNone(recommend(r, self.size, 60)[0])

    def test_batch_uses_kept_section_and_skips_stale(self):
        r = self.rows
        r[:30, 0] += 50 * np.sin(self.time[:30] * 90)
        d = dict(
            n=len(r),
            fps=60,
            mode=3,
            anchor=78,
            points=[],
            box=[0.2, 0.3, 0.2, 0.3],
            rows=r,
            size=self.size,
            used=800,
            width=800,
            keys={},
            settings={},
            span=(40, 240),
            cut=dict(start=40 / 60, end=4),
        )
        stale = dict(d, used=480)
        self.assertEqual(batch.apply_stabilization([d, stale]), {"手持轻稳": 1})
        self.assertNotIn("profile", stale)
        self.assertTrue(d["settings"]["lock"])
        self.assertEqual(d["anchor"], 78)
