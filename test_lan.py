import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

import engine
import lan
import lanjobs
import vault


class HostTest(unittest.TestCase):
    def setUp(self):
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.host = lan.Host("127.0.0.1/32", 0)

    def tearDown(self):
        self.host.stop()
        self.assertTrue(self.host.done.wait(12))
        self.assertFalse(self.host.jobs.root.exists())

    def send(self, path, body=None, **headers):
        request = urllib.request.Request(
            self.host.url + path,
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json", **headers},
        )
        with self.opener.open(request, timeout=5) as response:
            return response.read()

    def rpc(self, method, params):
        return json.loads(
            self.send("/mcp", dict(jsonrpc="2.0", method=method, id=1, params=params))
        )["result"]

    def test_lan_scope(self):
        self.assertIn(b"anchor", self.send("/"))
        for path, h, code in [
            ("/", {"Origin": "https://other.invalid"}, 403),
            ("/", {"Host": "host.invalid"}, 403),
            ("/mcp", {}, 405),
            ("/api", {}, 404),
        ]:
            with self.assertRaises(urllib.error.HTTPError) as ex:
                self.send(path, **h)
            self.assertEqual(ex.exception.code, code)
            ex.exception.close()
        with self.assertRaises(ValueError):
            lan.Host("0.0.0.0/0", 0)
        self.assertEqual(
            self.send("/mcp", dict(jsonrpc="2.0", method="notifications/initialized")),
            b"",
        )

    def test_mcp(self):
        reply = self.rpc("initialize", {"protocolVersion": "2025-11-25"})
        self.assertIn("tools", reply["capabilities"])
        self.assertEqual(len(self.rpc("tools/list", {})["tools"]), 6)

        def call(name, **args):
            r = self.rpc("tools/call", dict(name=name, arguments=args))
            return r if r.get("isError") else json.loads(r["content"][0]["text"])

        item = call("video_upload", data="YQ==", final=False)
        key = item["id"]
        self.assertTrue(
            call("video_upload", data="YQ==", final=False, id=key, offset=4)["isError"]
        )
        self.assertEqual(
            call("video_upload", data="YQ==", final=False, id=key, offset=1)["bytes"], 2
        )
        self.assertEqual(call("video_cancel", id=key)["state"], "cancelled")
        self.assertEqual(call("video_delete", id=key)["state"], "deleted")
        self.assertTrue(call("video_status", id=key)["isError"])

    def test_parameters(self):
        for bad in (
            {"anchor": -1},
            {"anchor": 1.2},
            {"path": "ignored"},
            {"profile": "盒装防抖"},
            {"box": [0, 0, 0.01, 0.5]},
            {"strength": True},
        ):
            with self.assertRaises(lanjobs.Problem):
                lanjobs.options(bad, 1)
        self.assertEqual(lanjobs.options({"anchor": 4}, 1)["anchor"], 4)


class Regression(unittest.TestCase):
    def test_bidirectional(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "test.avi")
            writer = cv.VideoWriter(
                path, cv.VideoWriter_fourcc(*"MJPG"), 30, (240, 140)
            )
            pattern = np.random.default_rng(9).integers(0, 255, (44, 44, 3), np.uint8)
            for i in range(85):
                img = np.zeros((140, 240, 3), np.uint8)
                img[48:92, 34 + i : 78 + i] = pattern
                writer.write(img)
            writer.release()
            for k in (1, 41, 77, 84):
                rows, size = engine.track(path, [[(56 + k) / 240, 0.5]], None, anchor=k)
                self.assertEqual(len(rows), 85)
                np.testing.assert_allclose(rows[:, 0], 56 + np.arange(85), atol=1.25)
                ms, _ = engine.transforms(
                    rows, size, 30, strength=100, lock=True, anchor=k, crop=False
                )
                self.assertAlmostEqual(ms[k, 0, 2], 0, places=3)

    def test_trimmed_proxy(self):
        import batch

        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "small.avi")
            writer = cv.VideoWriter(
                path, cv.VideoWriter_fourcc(*"MJPG"), 20, (640, 360)
            )
            rng = np.random.default_rng(302)
            image = rng.integers(0, 255, (360, 640, 3), dtype=np.uint8)
            for i in range(40):
                writer.write(np.roll(image, i, axis=1))
            writer.release()
            item = dict(
                n=40,
                fps=20,
                path=path,
                cut={"hero": 1},
                anchor=15,
                mode=1,
                box=None,
                points=[[0.5, 0.5]],
            )
            batch.set_trim([item], 0.5, 0.25)
            self.assertEqual(batch.bounds(item), (10, 35))
            for width in (480, 800, 1280):
                r, size = engine.track(
                    path, item["points"], None, width=width, anchor=15, span=(10, 35)
                )
                self.assertEqual(max(size), min(width, 640))
                self.assertEqual(len(r), 40)
                self.assertTrue(np.all(r[:10] == 0) and np.all(r[35:] == 0))
                ms, _ = engine.transforms(
                    r, size, 20, span=(10, 35), anchor=15, lock=True
                )
                np.testing.assert_allclose(ms[0], np.eye(3)[:2])
                np.testing.assert_allclose(ms[-1], np.eye(3)[:2])
            bad = dict(item, n=9, cut={"hero": 0})
            with self.assertRaises(ValueError):
                batch.set_trim([item, bad], 0.3, 0.25)
            self.assertEqual(batch.bounds(item), (10, 35))
            item["anchor"] = 0
            self.assertTrue(batch.problem(item))

    @unittest.skipUnless(__import__("os").name == "nt", "Windows DPAPI")
    def test_credentials(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(vault, "FILE", Path(d) / "temp"),
        ):
            config = ["http://127.0.0.1:1234", "test-model", "demo-only"]
            vault.save("local", config)
            self.assertNotIn(b"demo-only", vault.FILE.read_bytes())
            self.assertEqual(vault.read()["items"]["local"], config)
            vault.save("local", None)
            self.assertEqual(vault.read(), {"items": {}})
