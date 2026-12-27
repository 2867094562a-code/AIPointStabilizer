"""Offline checks for rigid products, moving objects and crop limits."""

import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path

import numpy as np
import cv2 as cv

import batch
import engine
from boxtrack import apply_cap, cap_geometry, BoxTracker, ColorAnchor
from presets import PROFILES
from stabilize import recommend, shock_weight


class TrackingTests(unittest.TestCase):
    def test_camera_refinement_is_bounded_and_global(self):
        points = np.array(
            [(x, y) for y in range(20, 480, 45) for x in range(30, 750, 55)], float
        )
        center = np.array([400.0, 240.0])
        matrix = np.eye(3)
        matrix[:2] = [[1.02, -0.03, 4], [0.03, 1.02, -5]]
        moved = points @ matrix[:2, :2].T + matrix[:2, 2]
        shift = engine.camera_shift
        np.testing.assert_allclose(
            shift(points, moved, matrix, len(points), center), 0, atol=1e-9
        )
        # A few points on another plane should have little influence.
        moved[::16] += [50, -33]
        d = shift(points, moved, matrix, len(points) - 10, center)
        self.assertLess(np.linalg.norm(d), 0.15)
        # Don't extrapolate from a foreground cluster or a weak consensus.
        np.testing.assert_array_equal(
            shift(points / 20, moved, matrix, len(points), center), [0, 0]
        )
        np.testing.assert_array_equal(shift(points, moved, matrix, 12, center), [0, 0])
        np.testing.assert_array_equal(
            shift(points, moved + 10, matrix, len(points), center), [0, 0]
        )

    def test_moving_hand_cannot_replace_a_confirmed_target(self):
        class Model:
            def update(self, frame):
                return True, (75, 50, 50, 60)

            def getTrackingScore(self):
                return 0.65

        f = np.full((320, 440, 3), 40, np.uint8)
        g = f[:, :, 0].copy()
        b = BoxTracker(f, g, np.array([100.0, 80.0]), np.array([50.0, 60.0]), Model())
        b.vit_streak = 5
        b.still_frames = 15
        b.age = 16
        with patch.object(b, "moving_object", return_value=np.array([144.0, 114.0])):
            pos, quality, _ = b.advance(f, g, np.eye(3), 0.91, 12)
        np.testing.assert_allclose(pos, [100, 80])
        self.assertGreater(quality, 0.35)

    def test_flat_top_of_box_keeps_body_mask(self):
        f = np.full((480, 320, 3), 50, np.uint8)
        f[94:145, 93:227] = (10, 90, 210)
        f[205:380, 96:224] = (166, 46, 192)
        for x in range(100, 220, 18):
            cv.line(f, (x, 220), (x + 6, 260), (255, 255, 255), 2)
        g = cv.cvtColor(f, cv.COLOR_BGR2GRAY)
        c = np.array([160.0, 232.0])
        size = np.array([156.0, 310.0])
        self.assertTrue(ColorAnchor(f, c, size).cap)
        b = BoxTracker(f, g, c, size, None)
        self.assertTrue(b.mark.body)
        self.assertIsNone(b.mark.pose)
        self.assertIsNotNone(b.features(g))

    def test_lid_geometry(self):
        mask = np.zeros((160, 220), np.uint8)
        cv.ellipse(mask, (100, 70), (60, 26), -12, 0, 360, 1, -1)
        x, y, r, z = cap_geometry(mask, (9, 11))
        np.testing.assert_allclose(
            [x, y, np.rad2deg(r), np.exp(z)], [109, 81, -12, 120], atol=1.7
        )
        self.assertIsNone(cap_geometry(mask[:, :125], (0, 0)))
        self.assertIsNone(cap_geometry(np.zeros_like(mask), (0, 0)))
        mask[:] = 0
        mask[28:68, 40:160] = 1
        self.assertIsNone(cap_geometry(mask, (0, 0)))

    def test_lid_rotation_and_depth_about_user_anchor(self):
        fps = 60
        t = np.arange(181) / fps
        rows = np.ones((len(t), 7))
        rows[:, :4] = [225.0, 400.0, 0.0, 0.0]
        phase = np.sin(2 * np.pi * 2.5 * t)
        poses = np.c_[
            225 + phase * 4, 300 - phase * 3, phase * 0.013, 5 + phase * 0.022
        ].tolist()
        poses[26:29] = [None] * 3
        poses[140] = [100, 290, 0.3, 4.7]
        self.assertTrue(apply_cap(rows, poses, fps, 60))
        np.testing.assert_allclose(rows[60, :4], [225, 400, 0, 0], atol=1e-6)
        np.testing.assert_allclose(rows[:, 5], rows[:, 6])
        self.assertLess(np.max(abs(np.diff(rows[:, 3]))), 0.01)
        m, _ = engine.transforms(
            rows,
            [450, 800],
            fps,
            *PROFILES["商品环绕"],
            product=True,
            profile="商品环绕",
            anchor=60,
        )
        tracked = engine.trail_points(np.c_[225 + phase * 4, 300 - phase * 3], m)
        self.assertLess(np.std(tracked[30:130], axis=0).max(), 0.22)
        poses[35:51] = [None] * 16
        before = rows.copy()
        self.assertFalse(apply_cap(rows, poses, fps, 60))
        np.testing.assert_array_equal(rows, before)

    def test_small_target_near_like_coloured_clutter(self):
        def frame(x):
            f = np.full((200, 320, 3), 45, np.uint8)
            if x is not None:
                cv.circle(f, (x, 89), 10, (140, 38, 190), -1)
            cv.circle(f, (120, 89), 10, (140, 38, 190), -1)
            return f

        f = frame(64)
        target = BoxTracker(
            f,
            cv.cvtColor(f, cv.COLOR_BGR2GRAY),
            np.array([64.0, 89.0]),
            np.array([21.0, 21.0]),
            None,
        )
        self.assertTrue(target.spot.active)
        self.assertIsNone(target.spot.find(frame(None), np.array([78.0, 89.0]), 1))
        self.assertIsNotNone(target.spot.find(frame(89), np.array([78.0, 89.0]), 1))

    def test_product_motion_does_not_require_model(self):
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root) / "local.avi")
            writer = cv.VideoWriter(
                path, cv.VideoWriter_fourcc(*"MJPG"), 30, (240, 320)
            )
            self.assertTrue(writer.isOpened())
            for i in range(36):
                f = np.full((320, 240, 3), 55, np.uint8)
                x = 120 + round(5 * np.sin(i * 0.45))
                cv.ellipse(f, (x, 90), (41, 16), -10, 0, 360, (30, 20, 220), -1)
                cv.rectangle(f, (x - 45, 116), (x + 45, 243), (165, 165, 160), 2)
                writer.write(f)
            writer.release()
            with patch.object(
                engine, "model", side_effect=AssertionError("unexpected model request")
            ):
                rows, size = engine.track(
                    path,
                    [],
                    [64 / 240, 64 / 320, 112 / 240, 194 / 320],
                    product=True,
                    anchor=21,
                    span=(7, 34),
                )
            self.assertEqual(
                recommend(rows[7:34], size, 30, product=True)[0], "商品环绕"
            )
            np.testing.assert_array_equal(rows[:7], 0)
            np.testing.assert_array_equal(rows[34:], 0)
            np.testing.assert_allclose(rows[21, :2], [120.0, 161.0])
            self.assertLess(abs(np.ptp(rows[7:34, 0]) - 10), 1.0)

    def test_pan_discontinuity_and_static_zoom(self):
        fps = 60
        r = np.tile([225.0, 400.0, 0.0, 0.0, 1.0], (200, 1))
        m, z = engine.transforms(r, [450, 800], fps)
        self.assertEqual(z, 1.0)
        np.testing.assert_allclose(m, np.tile(np.eye(3)[:2], (200, 1, 1)))
        r[:, 0] += np.arange(len(r)) * 12
        self.assertAlmostEqual(max(shock_weight(r[:, :2], [450, 800], fps)), 0.0)
        self.assertEqual(recommend(r, [450, 800], fps)[0], "横移跟拍")
        r[56:90, 4] = 0
        self.assertIsNone(recommend(r, [450, 800], fps)[0])

    def test_product_batch_and_fallback(self):
        r = np.tile([225.0, 400.0, 0.0, 0.0, 1.0, 1.0, 1.0], (121, 1))
        d = dict(
            n=121,
            fps=30,
            mode=4,
            anchor=65,
            points=[],
            box=[0.2, 0.2, 0.3, 0.4],
            rows=r,
            size=[450, 800],
            used=800,
            width=800,
            keys={},
            settings={},
            span=(0, 121),
            cut=dict(start=0, end=121 / 30),
        )
        r[:, 5] += np.arange(len(r)) * 0.001
        self.assertEqual(batch.apply_stabilization([d]), {"盒装防抖": 1})
        self.assertTrue(d["settings"]["lock"])
        self.assertEqual(batch.apply_stabilization([d], "低裁切"), {})
        r[75:82, 0] += 33
        self.assertEqual(batch.apply_stabilization([d]), {"急抖修复": 1})
