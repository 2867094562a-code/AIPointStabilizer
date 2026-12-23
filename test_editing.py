"""Regression tests for trim, tracking, project and export decisions."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import batch
import main


class Editing(unittest.TestCase):
    def setUp(self):
        a = self.a = object.__new__(main.App)
        a.__dict__.update(
            busy=False,
            path="clip.mp4",
            r=None,
            n=36,
            fps=30.0,
            cut=dict(start=14 / 30, end=1.2, speeds=[1] * 5),
            i=25,
            mode=3,
            view=0,
            anchor=20,
            box=[0.3, 0.2, 0.4, 0.6],
            subject="主体",
            points=[],
            failures={},
            used=480,
            span=(14, 36),
            rows=np.ones((36, 7)),
            ms=np.ones((36, 2, 3)),
            size=[270, 480],
            W=450,
            H=800,
            keys={},
            bounds=(280, 0, 200, 356),
        )
        a.quality = Mock()
        a.quality.get.return_value = 480
        for f in [
            "stop",
            "note",
            "show",
            "seek_in",
            "update",
            "drawtime",
            "goto",
            "job",
            "analyze",
            "lock_indicator",
            "draw",
            "refresh_library",
        ]:
            setattr(a, f, Mock())

    def test_gate_all_modes(self):
        a = self.a
        for mode in range(5):
            a.mode = mode
            a.points = [[0.4, 0.4]] * mode if mode in (1, 2) else []
            a.box = [0.3, 0.2, 0.4, 0.6] if mode in (3, 4) else None
            a.rows = None
            self.assertFalse(a.covered(a.cut))
            with (
                patch.object(main.mb, "askyesno", return_value=True),
                patch.object(main.fd, "asksaveasfilename") as save,
            ):
                a.export_timeline()
                save.assert_not_called()
                a.analyze.assert_called_once_with(after=a.export_timeline)
                a.analyze.reset_mock()
        a.job.assert_not_called()

    def test_export_cancel_and_edit_only(self):
        a = self.a
        a.rows = a.ms = None
        with (
            patch.object(main.mb, "askyesno", return_value=False),
            patch.object(main.fd, "asksaveasfilename", return_value="out.mp4") as save,
        ):
            a.export_timeline()
            save.assert_not_called()
            a.analyze.assert_not_called()
            a.export_timeline(edit_only=True)
            with patch.object(main.retime, "render") as render:
                a.job.call_args.args[0](lambda _: None)
                np.testing.assert_equal(render.call_args.args[2], np.eye(3)[None, :2])

    def test_span_proxy_and_reference(self):
        a = self.a
        self.assertTrue(a.covered(a.cut))
        self.assertFalse(a.covered(dict(start=0.6, end=1.2)))
        a.quality.get.return_value = 1280
        self.assertFalse(a.covered(a.cut))
        with patch.object(main.mb, "askyesnocancel", return_value=None):
            a.export_timeline()
            a.analyze.assert_not_called()
        a.anchor = 12
        a.export_timeline()
        a.seek_in.assert_called_once()
        self.assertEqual(batch.status(batch.state(a)), "目标在片段外")
        a.job.assert_not_called()

    def test_correction_coordinates(self):
        a = self.a
        for i, x, y in [
            (5, 380, 170),
            (25, 5, 170),
            (25, 480, 170),
            (25, 380, 356),
            (20, 380, 170),
        ]:
            a.i = i
            a.correct(SimpleNamespace(x=x, y=y))
        self.assertEqual(a.keys, {})
        a.update.assert_not_called()
        a.i = 25
        a.correct(SimpleNamespace(x=380, y=178))
        self.assertEqual(a.keys, {25: [0.5, 0.5]})

    def test_adjust_and_find_unresolved(self):
        a = self.a
        a.rows[[4, 25, 30], 4] = 0.1
        keys = batch.valid_keys({5: [0, 0], 20: [1, 1], 25: [0.5, 0.5]}, 20, 14, 36)
        self.assertEqual(list(keys), [25])
        a.adjusted = batch.adjust(a.rows, a.size, keys, 20, 14, 36)
        np.testing.assert_equal(a.rows[:21], a.adjusted[:21])
        self.assertEqual(a.rows[25, 4], 0.1)
        self.assertEqual(a.adjusted[25, 4], 1)
        a.weak_frame()
        a.goto.assert_called_once_with(30, exact=True)

    def test_preset_keeps_existing_box(self):
        a = self.a
        a.rows = a.ms = None
        a.modes = [Mock() for _ in range(5)]
        a.v = {
            key: Mock()
            for key in "lock rotate scale crop strength zoom smooth keep".split()
        }
        a.labels = {}
        a.profile = Mock()
        a.ensure_kept = Mock()
        a.invalidate = Mock()
        original = (a.box, a.subject, a.anchor)
        for profile, mode in [("盒装防抖", 4), ("低裁切", 3), ("商品环绕", 4)]:
            a.use_profile(profile)
            self.assertEqual(a.mode, mode)
            self.assertEqual((a.box, a.subject, a.anchor), original)

    def test_batch_serializes_all_clips(self):
        a = self.a
        a.paths = ["a.mp4", "b.mp4"]
        a.clips = {}
        a.profile = Mock()
        a.profile.get.return_value = "自定义"
        a.v = {}
        a.path = a.paths[0]
        a.keys = {25: [0.3, 0.5]}
        batch.remember(a)
        a.path = a.paths[1]
        a.keys = {}
        a.anchor = 27
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "set.apsbatch"
            with patch.object(batch.fd, "asksaveasfilename", return_value=str(path)):
                batch.save_project(a)
            data = json.loads(path.read_text(encoding="utf8"))
        first, second = data["clips"]
        self.assertEqual(data["active"], "b.mp4")
        self.assertEqual((first["anchor"], second["anchor"]), (20, 27))
        self.assertIn("25", first["keys"])
        self.assertEqual(second["keys"], {})
        np.testing.assert_equal(first["rows"], a.rows)
