"""Transport, budget and retained-range regressions. No external calls."""

import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

import cv2 as cv
import numpy as np

import providers
import vision
import mimo


class AdvisorTests(unittest.TestCase):
    def setUp(self):
        self.url, self.model = providers.SERVICES["OpenAI"]
        self.request = ("OpenAI", self.url, self.model, "mock-token")
        self.plan = dict(
            product="纸盒",
            start=0.1,
            end=0.9,
            hero=0.5,
            speeds=[1, 1, 1.4, 1, 1],
            reason="展示主体",
        )
        self.reply = ({}, json.dumps(self.plan, ensure_ascii=False))

    def test_opt_in_transport(self):
        answer = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            dict(
                                mode="推拉防抖",
                                strength=80,
                                smooth=75,
                                keep=85,
                                zoom=115,
                            )
                        )
                    }
                }
            ]
        }
        with patch("providers.urllib.request.build_opener") as make:
            opener = make.return_value
            opener.open.return_value.__enter__.return_value.read.return_value = (
                json.dumps(answer).encode()
            )
            params = providers.suggest(
                *self.request,
                "放大上限为12%。",
                stats={"rapid_zoom_pct": 2.5},
                modes=("推拉防抖", "云台步行"),
            )
            self.assertEqual(params["mode"], "推拉防抖")
            self.assertEqual(params["zoom"], 112)
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, self.url + "/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer mock-token")
            self.assertNotIn(b"mock-token", request.data)
            body = json.loads(request.data)
            self.assertFalse(body["store"])
            self.assertEqual(body["max_completion_tokens"], 512)
            self.assertEqual(body["response_format"]["type"], "json_object")
            self.assertNotIn(b"image_url", request.data)
            self.assertIn(b"rapid_zoom_pct", request.data)
            providers.complete(
                "OpenAI",
                "https://example.invalid/v1",
                self.model,
                "mock-token",
                "test",
                64,
            )
            self.assertNotIn("store", json.loads(opener.open.call_args.args[0].data))
        self.assertEqual(providers.requested_zoom("最多放大 112%"), 112)
        self.assertEqual(providers.requested_zoom("4k 100% 播放"), 160)
        self.assertFalse(providers.is_openai("OpenAI", self.url + ".invalid"))

    def test_failure_is_redacted_and_no_fallback(self):
        with patch("providers.urllib.request.build_opener") as make:
            req = make.return_value.open
            req.side_effect = urllib.error.HTTPError(
                self.url, 401, "mock-token", {}, io.BytesIO(b"mock-token")
            )
            with self.assertRaisesRegex(ValueError, "401") as ctx:
                providers.suggest(*self.request, "减少抖动")
            self.assertNotIn("mock-token", str(ctx.exception))
            req.assert_called_once()
            with self.assertRaisesRegex(ValueError, "异常字符"):
                providers.complete(*self.request[:3], "mock-token\nbad", "test", 64)
            req.assert_called_once()
        with patch.object(providers, "complete", return_value=({}, "{}")):
            with self.assertRaisesRegex(ValueError, "有效参数"):
                providers.suggest(*self.request, "test")

    def test_visual_cut_and_grid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "file-must-stay-local.avi")
            writer = cv.VideoWriter(path, cv.VideoWriter_fourcc(*"MJPG"), 12, (96, 128))
            self.assertTrue(writer.isOpened())
            for j in range(36):
                writer.write(
                    np.full(
                        (128, 96, 3),
                        (215, 45, 27) if 12 <= j < 24 else (5, 25, 235),
                        np.uint8,
                    )
                )
            writer.release()
            with patch.object(vision, "complete", return_value=self.reply) as send:
                plan = vision.plan(
                    path,
                    "mock-token",
                    service="OpenAI",
                    url=self.url,
                    model=self.model,
                    bounds=(1, 2),
                )
                parts = send.call_args.args[4]
                self.assertNotIn(path, json.dumps(parts))
                images = [
                    item["image_url"] for item in parts if item["type"] == "image_url"
                ]
                self.assertEqual(len(images), 1)
                self.assertEqual(images[0]["detail"], "low")
                pixels = cv.imdecode(
                    np.frombuffer(
                        base64.b64decode(images[0]["url"].split(",")[1]), np.uint8
                    ),
                    1,
                )
                self.assertLessEqual(max(pixels.shape), 512)
                self.assertLess(int(pixels[:, :, 2].max()), 96)
                self.assertGreater(int(pixels[:, :, 0].mean()), 180)
                self.assertEqual(
                    (plan["start"], plan["hero"], plan["end"]), (1.1, 1.5, 1.9)
                )
                self.assertLess(plan["speeds"][2], 1.0)
                vision.plan(path, "mock-token", bounds=(1, 2))
                parts = send.call_args.args[4]
                self.assertEqual(sum(item["type"] == "image_url" for item in parts), 9)
            with self.assertRaises(ValueError):
                list(vision.sample(path, bounds=(2, 2.03)))

    def test_only_retained_motion_is_sent(self):
        rows = np.tile([225.0, 400.0, 0.0, 0.0, 1.0], (180, 1))
        rows[:60, :4] = np.nan
        rows[120:, :4] = np.nan
        rows[60:120, 3] = np.sin(np.arange(60) * 0.41) * 0.02
        info = mimo.describe(rows[60:120], [450, 800], 60)
        self.assertGreater(info["rapid_zoom_pct"], 1.5)
        with patch.object(mimo, "complete", return_value=self.reply) as send:
            result = mimo.recommend(rows, 60, "mock-token", bounds=(1.0, 2.0))
            payload = json.loads(send.call_args.args[4].splitlines()[-1])
            self.assertEqual(payload["seconds"], 1.0)
            self.assertEqual(len(payload["motion"]), 2)
            self.assertEqual((result["start"], result["end"]), (1.1, 1.9))
        self.assertEqual(mimo.segment(120, 30, (0.001, 1.5))[:2], (1, 45))
        with self.assertRaises(ValueError):
            mimo.describe(np.zeros((50, 5)), [450, 800], 60)
