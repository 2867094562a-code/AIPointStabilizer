import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
import cv2 as cv
import numpy as np

import batch
import delivery
import engine
import exchange
import formats
import projects
import retime
import rhythm


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        scope = tempfile.TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.root = Path(scope.name)
        self.source = self.root / "演示.avi"
        encoder = cv.VideoWriter(
            str(self.source), cv.VideoWriter_fourcc(*"MJPG"), 30, (240, 144)
        )
        for i in range(18):
            frame = np.full((144, 240, 3), (50, 40, 30), np.uint8)
            cv.rectangle(frame, (60 + i, 35), (120 + i, 100), (64, 120, 215), -1)
            cv.putText(frame, "Z", (68 + i, 79), 0, 1, (255, 255, 255), 3)
            encoder.write(frame)
        encoder.release()
        self.clip = dict(
            path=str(self.source),
            n=18,
            fps=30,
            mode=3,
            points=[],
            anchor=5,
            box=[0.25, 0.2, 0.3, 0.56],
            width=480,
            used=None,
            span=None,
            keys={},
            profile="自定义",
            cut=dict(
                start=0.1,
                end=0.5,
                method="采样",
                speeds=[1] * 5,
                music=rhythm.DEMO,
                hero=0.3,
            ),
            settings=dict(lock=True, scale=True),
            rows=None,
        )

    def test_batch_targets(self):
        d = self.clip
        batch.set_trim([d], 0.1, 0.1)
        self.assertEqual(batch.bounds(d), (3, 15))
        self.assertEqual(batch.problem(d), "")
        self.assertEqual(batch.problem(dict(d, anchor=15)), "目标在片段外")
        self.assertEqual(batch.problem(dict(d, box=None)), "待选目标")
        self.assertTrue(batch.problem(dict(d, mode=2, box=None, points=[[0.3, 0.5]])))
        with self.assertRaises(ValueError):
            batch.set_trim([d, dict(d, n=2)], 0, 0.25)
        self.assertEqual(batch.bounds(d), (3, 15))

    @unittest.skipUnless(os.name == "nt", "Windows project protection")
    def test_native(self):
        path = self.root / "测试.aipoint"
        projects.write(
            path, dict(active=self.clip["path"], clips=[self.clip], version=1)
        )
        raw = path.read_bytes()
        self.assertNotIn(self.clip["path"].encode(), raw)
        d = projects.read(path)["clips"][0]
        batch.validate(d, self.clip["settings"])
        self.assertEqual(d, self.clip)
        path.write_bytes(raw[:-4])
        with self.assertRaises(ValueError):
            projects.read(path)
        path.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            projects.read(path)

    def test_toggles_non_destructive(self):
        cut = self.clip["cut"]
        cut.update(
            speeds=[1.5] * 5, pre_beat=[0.8] * 5, show_beats=False, show_speed=False
        )
        self.assertEqual(retime.effective(cut)["speeds"], [1.5] * 5)
        muted = retime.effective(dict(cut, beats_on=False))
        self.assertEqual(muted["speeds"], [0.8] * 5)
        self.assertFalse(muted["music"])
        self.assertTrue(muted["sound"])
        self.assertEqual(retime.effective(dict(cut, speed_on=False))["speeds"], [1] * 5)
        self.assertTrue(cut["music"])

    def test_serial_delivery_and_exchange(self):
        d = self.clip
        events = []
        with patch.object(engine, "model", side_effect=OSError):
            result = batch.track_one(d, lambda _: None)
        self.assertFalse(result[-1])
        d.update(
            rows=result[3][0],
            size=result[3][1],
            used=480,
            span=(3, 15),
            keys={10: [0.4, 0.5]},
        )
        self.assertTrue(batch.current(d))
        again = dict(d, cut=dict(d["cut"], start=0.2), anchor=7)
        self.assertFalse(batch.current(again))
        with (
            patch.object(engine, "model", side_effect=OSError),
            patch.object(engine, "track", wraps=engine.track) as track,
        ):
            ok, bad, warnings, folder = delivery.process(
                [d, dict(d, n=99), again],
                self.root,
                formats.DEFAULT,
                exchange.TYPES[-1],
                True,
                False,
                lambda _: None,
                events.append,
            )
        self.assertEqual(len(bad), 1)
        self.assertEqual([x["frames"] for x in ok], [24, 18])
        self.assertEqual(len([v for k, v in events if k == "clip_result"]), 1)
        self.assertTrue(track.called)
        self.assertEqual(len(set(x["file"] for x in ok)), 2)
        self.assertEqual(engine.probe(str(ok[0]["file"]))[:2], (24, 60))
        xml = ET.parse(folder / "Premiere.xml")
        self.assertEqual(xml.findtext("sequence/duration"), "42")
        self.assertEqual(
            [
                item.findtext("start")
                for item in xml.findall("sequence/media/video/track/clipitem")
            ],
            ["0", "24"],
        )
        self.assertEqual(len(xml.findall("sequence/media/audio/track/clipitem")), 4)
        project = json.loads((folder / "draft_content.json").read_text(encoding="utf8"))
        self.assertEqual(project["duration"], 700000)
        self.assertEqual(len(project["tracks"][0]["segments"]), 2)
        self.assertTrue(
            all(Path(i["path"]).is_file() for i in project["materials"]["videos"])
        )
        jsx = (folder / "AfterEffects.jsx").read_text(encoding="ascii")
        self.assertIn("003.mp4", jsx)
        self.assertNotIn("__ITEMS__", jsx)

    def test_mixed_resolution_premiere(self):
        clips = [
            dict(
                file=self.root / f"{i}.mp4",
                frames=60,
                width=w,
                height=h,
                has_audio=i == 1,
            )
            for i, (w, h) in enumerate([(480, 360), (320, 240), (1080, 1920)])
        ]
        exchange.premiere(self.root, clips)
        tree = ET.parse(self.root / "Premiere.xml")
        items = tree.findall("sequence/media/video/track/clipitem")
        self.assertEqual(
            [item.findtext("filter/effect/parameter/value") for item in items],
            [None, "150", "18.75"],
        )
        self.assertFalse(tree.findall("sequence/media/audio/track/clipitem/filter"))

    def test_local_draft_picker(self):
        settings = self.root / "JianyingPro" / "User Data" / "Config"
        settings.mkdir(parents=True)
        destination = self.root / "草稿文件夹"
        destination.mkdir()
        path = str(destination).replace(chr(92), chr(92) * 2)
        (settings / "globalSetting").write_text(
            "currentCustomDraftPath=" + path, encoding="utf8"
        )
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            self.assertEqual(exchange.draft_root(), destination)
            self.assertFalse(list(destination.iterdir()))

    def test_cancel_preserves_file(self):
        dest = self.root / "kept.mp4"
        dest.write_bytes(b"keep")

        def cancel(value):
            if value > 0.1:
                raise InterruptedError("取消")

        with self.assertRaises(InterruptedError):
            delivery.process(
                [self.clip],
                dest,
                formats.DEFAULT,
                "",
                False,
                True,
                cancel,
                lambda _: None,
            )
        self.assertEqual(dest.read_bytes(), b"keep")
        self.assertFalse(any(x.is_dir() for x in self.root.iterdir()))

    def test_no_audio(self):
        with self.assertRaisesRegex(ValueError, "音频"):
            retime.render(
                str(self.source),
                str(self.root / "mute.wav"),
                None,
                None,
                0,
                0.5,
                [1] * 5,
                preset="WAV · PCM",
            )
        self.assertFalse((self.root / "mute.wav").exists())

    def test_scale_measurement(self):
        a = np.random.default_rng(42).integers(0, 255, (144, 240), np.uint8)
        m = cv.getRotationMatrix2D((120, 72), 0, 1.035)
        b = cv.warpAffine(a, m, (240, 144))
        self.assertLess(abs(engine.scene_depth(a, b) - np.log(1.035)), 0.005)
        self.assertEqual(engine.scene_depth(a * 0, b * 0), 0)
        p = np.float32([[120, 72]])
        local = engine.local_motion(a, b, p, p, np.array([True]), np.eye(3))
        self.assertLess(abs(np.linalg.norm(local[0, :2]) - 1.035), 0.009)
        np.testing.assert_allclose(local @ [120, 72, 1], [120, 72, 1], atol=0.01)
