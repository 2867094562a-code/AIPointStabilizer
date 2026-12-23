"""Bounded, single-worker video queue shared by the LAN web app and MCP."""

import json
import multiprocessing as mp
import queue
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from presets import PROFILES

LIMIT = 256 * 1024**2
TTL = 3600
METHODS = ("光流", "RIFE", "采样")
SOUNDS = ("原声", "静音", "120 BPM")
CLOSED = ("done", "cancelled", "failed")
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def number(x, lo, hi):
    if type(x) not in (int, float) or not lo <= x <= hi:
        raise Problem("参数不在可用范围内")
    return float(x)


def options(data, duration):
    if not isinstance(data, dict) or set(data) - {
        "profile",
        "strength",
        "method",
        "sound",
        "speeds",
        "box",
        "points",
        "start",
        "end",
        "width",
        "anchor",
    }:
        raise Problem("不支持的参数")
    name = data.get("profile", "手持轻稳")
    method = data.get("method", "光流")
    sound = data.get("sound", "原声")
    if (
        not isinstance(name, str)
        or name not in PROFILES
        or method not in METHODS
        or sound not in SOUNDS
    ):
        raise Problem("请选择有效的预设、补帧和声音")
    strength = round(number(data.get("strength", PROFILES[name][0]), 0, 100))
    start = number(data.get("start", 0), 0, duration)
    end = min(
        duration, number(data.get("end", duration), start + 0.15, duration + 0.001)
    )
    speeds = data.get("speeds", [1] * 5)
    if type(speeds) != list or len(speeds) != 5:
        raise Problem("需要五个速度节点")
    speeds = [number(v, 0.5, 2) for v in speeds]
    points = data.get("points", [])
    box = data.get("box")
    if (
        type(points) != list
        or len(points) > 10
        or any(type(p) != list or len(p) != 2 for p in points)
    ):
        raise Problem("最多可选十个跟踪点")
    points = [[number(v, 0, 1) for v in p] for p in points]
    if box is not None:
        if points or type(box) != list or len(box) != 4:
            raise Problem("请使用归一化矩形框")
        x, y, w, h = [number(v, 0, 1) for v in box]
        if min(w, h) < 0.05 or x + w > 1.000001 or y + h > 1.000001:
            raise Problem("请在画面内框选，宽高至少为画面的 5%")
        box = [x, y, w, h]
    if name in ("商品环绕", "盒装防抖") and not box:
        raise Problem("请先框选商品")
    width = data.get("width", 800)
    if type(width) != int or width not in (480, 800, 1280):
        raise Problem("请选择跟踪分辨率")
    anchor = data.get("anchor", 0)
    if type(anchor) != int or not 0 <= anchor < 7300:
        raise Problem("参考帧无效")
    return dict(
        width=width,
        anchor=anchor,
        profile=name,
        strength=strength,
        method=method,
        sound=sound,
        speeds=speeds,
        points=points,
        box=box,
        start=start,
        end=end,
    )


def prepare(folder):
    # Accept only local ISO media files. Never pass the original container to OpenCV.
    import engine as e

    raw = folder / "upload.bin"
    src = folder / "input.mp4"
    source = [
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-enable_drefs",
        "0",
        "-use_absolute_path",
        "0",
        "-i",
        str(raw),
    ]

    def run(args, timeout):
        return subprocess.check_output(
            args,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=FLAGS,
        )

    info = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                *source,
                "-show_entries",
                "stream=codec_type,codec_name,width,height,duration,nb_frames",
                "-of",
                "json",
            ],
            18,
        )
    )
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    if v["codec_name"] not in {"hevc", "h264", "mpeg4", "av1"}:
        raise Problem("请改用 H.264 或 HEVC 视频")
    if not (
        64 <= min(v["width"], v["height"])
        and max(v["width"], v["height"]) <= 4096
        and v["width"] * v["height"] <= 9000000
    ):
        raise Problem("视频分辨率超出范围，请使用 4K 以内的素材")
    if not 0.2 <= float(v["duration"]) <= 120.1 or not 2 <= int(v["nb_frames"]) <= 7300:
        raise Problem("请选择时长 0.2 至 120 秒、最多 7300 帧的普通 MP4 或 MOV")
    run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *source,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-t",
            "120",
            "-fs",
            str(LIMIT + 8 * 1024**2),
            str(src),
        ],
        75,
    )
    n, fps, w, h = e.probe(str(src))
    if not (
        1 <= fps <= 121
        and 2 <= n <= 7300
        and 0.15 <= n / fps <= 121
        and min(w, h) / max(w, h) >= 0.15
    ):
        raise Problem("视频帧率、时长或比例不受支持")
    cap = e.cv.VideoCapture(str(src))
    try:
        ok, image = cap.read()
        if not ok:
            raise ValueError()
        k = min(1, 800 / max(w, h))
        image = e.cv.resize(
            image, (round(w * k), round(h * k)), interpolation=e.cv.INTER_AREA
        )
        (folder / "poster.jpg").write_bytes(e.cv.imencode(".jpg", image)[1].tobytes())
    finally:
        cap.release()
    return dict(width=w, height=h, fps=round(fps, 3), duration=n / fps, frames=n)


def process(folder, settings, pipe, cancel):
    last = 0

    def report(stage, fraction):
        nonlocal last
        if cancel.is_set():
            raise InterruptedError()
        now = time.monotonic()
        if now - last > 0.25:
            pipe.send((stage, min(99, int(fraction * 100))))
            last = now

    try:
        if settings is None:
            pipe.send(("ready", prepare(folder)))
            return
        import engine as e
        import retime, rhythm

        src = str(folder / "input.mp4")
        d = settings
        name = d["profile"]
        product = name in ("商品环绕", "盒装防抖")
        n, fps, _, _ = e.probe(src)
        span = e.interval(d, n, fps)
        _, smooth, keep, zoom, lock, rotate, scale = PROFILES[name]
        rows, size = e.track(
            src,
            d["points"],
            d["box"],
            lambda f: report("tracking", f * 0.42),
            product=product,
            anchor=d["anchor"],
            width=d["width"],
            span=span,
        )
        ms, z = e.transforms(
            rows,
            size,
            fps,
            strength=d["strength"],
            smooth=smooth,
            keep=keep,
            zoom=zoom,
            lock=lock or bool(d["points"] or d["box"]),
            rotate=rotate,
            scale=scale or (bool(d["box"]) and name == "手持轻稳"),
            crop=True,
            product=product,
            profile=name,
            span=span,
            anchor=d["anchor"],
        )
        details = {}
        count, _ = retime.render(
            src,
            str(folder / "result.mp4"),
            ms,
            size,
            d["start"],
            d["end"],
            d["speeds"],
            lambda f: report("rendering", 0.42 + 0.58 * f),
            1920,
            d["sound"] == "原声",
            d["method"] == "RIFE",
            rhythm.DEMO if d["sound"] == "120 BPM" else "",
            details,
            method=d["method"],
        )
        pipe.send(
            (
                "done",
                dict(
                    frames=count,
                    fps=60,
                    duration=round(count / 60, 3),
                    zoom=round(float(z), 3),
                    neural_frames=details.get("neural", 0),
                ),
            )
        )
    except InterruptedError:
        pipe.send(("cancelled", 0))
    except Problem as ex:
        pipe.send(("failed", str(ex)))
    except Exception:
        pipe.send(
            (
                "failed",
                "无法读取视频，请上传普通 MP4 / MOV"
                if settings is None
                else "处理失败，请检查视频或重新选择跟踪区域",
            )
        )
    finally:
        pipe.close()


class Item:
    def __init__(self, root, ip):
        self.id = secrets.token_urlsafe(18)
        self.ip = ip
        self.folder = root / self.id
        self.folder.mkdir()
        self.state = "uploading"
        self.changed = time.monotonic()
        self.size = self.progress = 0
        self.info = self.output = self.settings = self.error = None
        self.cancel = mp.get_context("spawn").Event()
        self.writing = False
        self.readers = 0


class Queue:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="AI-Point-LAN-", ignore_cleanup_errors=True
        )
        self.root = Path(self.tmp.name)
        self.items = {}
        self.lock = threading.RLock()
        self.frame_slot = threading.BoundedSemaphore(1)
        self.active = None
        self.pending = queue.Queue()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def find(self, key):
        with self.lock:
            item = self.items.get(key) if isinstance(key, str) else None
            if not item:
                raise Problem("任务不存在或已过期", 404)
            return item

    def snapshot(self, key, url):
        with self.lock:
            a = self.find(key)
            result = dict(id=a.id, state=a.state, progress=a.progress, bytes=a.size)
            if a.info:
                result.update(video=a.info, poster=url + "/api/" + a.id + "/poster")
            if a.error:
                result.update(error=a.error)
            if a.state == "done":
                result.update(
                    output=a.output, download=url + "/api/" + a.id + "/download"
                )
            if a.state in ("queued", "preparing") and self.active is not a:
                result["position"] = 1 + sum(
                    b is not self.active
                    and b.state in ("queued", "preparing")
                    and b.changed < a.changed
                    for b in self.items.values()
                )
            return result

    def receive(self, stream, length, ip, key=None, offset=0, final=True):
        if not 0 < length <= LIMIT:
            raise Problem("单个视频上限 256 MiB", 413)
        if type(final) != bool or type(offset) != int:
            raise Problem("分块参数错误")
        with self.lock:
            if self.stop.is_set():
                raise Problem("服务已关闭", 503)
            if key is None:
                if offset:
                    raise Problem("首块偏移应为 0")
                if (
                    len(self.items) >= 12
                    or sum(b.state not in CLOSED for b in self.items.values()) >= 6
                ):
                    raise Problem("任务已满，请删除已完成任务或稍后再试", 429)
                if shutil.disk_usage(self.root).free < 2 * 1024**3:
                    raise Problem("主机磁盘空间不足", 507)
                a = Item(self.root, ip)
                self.items[a.id] = a
            else:
                a = self.find(key)
            if a.state != "uploading" or a.size != offset or a.writing:
                raise Problem("请核对上传偏移和任务状态", 409)
            if length + offset > LIMIT:
                raise Problem("素材过大", 413)
            a.writing = True
        try:
            with (a.folder / "upload.bin").open("ab") as f:
                remaining = length
                while remaining:
                    chunk = stream.read(min(remaining, 256 * 1024))
                    if not chunk or a.cancel.is_set():
                        raise Problem("上传中断")
                    f.write(chunk)
                    remaining -= len(chunk)
            with self.lock:
                a.size += length
                a.changed = time.monotonic()
                if a.cancel.is_set():
                    a.state = "cancelled"
                elif final:
                    a.state = "preparing"
                    self.pending.put(a)
                return a.id
        except Exception:
            with self.lock:
                a.state = "failed"
                a.error = "上传中断"
            raise
        finally:
            with self.lock:
                a.writing = False

    def frame(self, key, index):
        if type(index) != int or index < 0:
            raise Problem("参考帧无效")
        with self.lock:
            a = self.find(key)
            if not a.info or index >= a.info["frames"]:
                raise Problem("请等待素材就绪并检查参考帧")
            if not index:
                return (a.folder / "poster.jpg").read_bytes()
            if a.state != "ready":
                raise Problem("请在提交处理之前选择参考帧", 409)
            if not self.frame_slot.acquire(False):
                raise Problem("正在读取另一帧，请稍后重试", 429)
            a.readers += 1
        try:
            import cv2 as cv

            c = cv.VideoCapture(str(a.folder / "input.mp4"))
            try:
                if not c.set(cv.CAP_PROP_POS_FRAMES, index):
                    raise Problem("无法定位参考帧")
                ok, f = c.read()
                if not ok:
                    raise Problem("无法解码参考帧")
                k = min(1, 800 / max(f.shape[:2]))
                return cv.imencode(
                    ".jpg", cv.resize(f, None, fx=k, fy=k, interpolation=cv.INTER_AREA)
                )[1].tobytes()
            finally:
                c.release()
        finally:
            with self.lock:
                a.readers -= 1
                self.frame_slot.release()

    def submit(self, key, settings):
        with self.lock:
            a = self.find(key)
            if a.state != "ready":
                raise Problem("请等待视频就绪，每次上传只能提交一次", 409)
            config = options(settings, a.info["duration"])
            import engine

            lo, hi = engine.interval(
                config, a.info["frames"], a.info["frames"] / a.info["duration"]
            )
            if "anchor" not in settings:
                config["anchor"] = lo
            if not lo <= config["anchor"] < hi and (config["points"] or config["box"]):
                raise Problem("请从保留范围内选择参考帧")
            if config["anchor"] >= a.info["frames"]:
                raise Problem("参考帧超出视频范围")
            a.settings = config
            a.state = "queued"
            a.changed = time.monotonic()
            self.pending.put(a)

    def remove(self, key, cancel_only=False):
        with self.lock:
            a = self.find(key)
            if a.readers:
                raise Problem("正在传输，请稍后再试", 409)
            if a.state not in CLOSED:
                a.cancel.set()
                if a.writing or (
                    self.active is a
                    and a.state in ("tracking", "rendering", "preparing", "cancelling")
                ):
                    a.state = "cancelling"
                    return {"state": a.state}
                a.state = "cancelled"
            if cancel_only:
                return {"state": a.state}
            del self.items[key]
        shutil.rmtree(a.folder, ignore_errors=True)
        return {"state": "deleted"}

    def loop(self):
        while not self.stop.is_set():
            with self.lock:
                old = [
                    a.id
                    for a in self.items.values()
                    if not a.writing
                    and not a.readers
                    and a.state in (*CLOSED, "ready", "uploading")
                    and time.monotonic() - a.changed > TTL
                ]
            for key in old:
                try:
                    self.remove(key)
                except Problem:
                    pass
            try:
                a = self.pending.get(timeout=0.5)
            except queue.Empty:
                continue
            with self.lock:
                if a.cancel.is_set():
                    a.state = "cancelled"
                    continue
                self.active = a
                a.state = "preparing" if a.settings is None else "tracking"
            try:
                self.run(a)
            except Exception:
                with self.lock:
                    a.error = "主机未能完成处理"
                    a.state = "failed"
            finally:
                with self.lock:
                    self.active = None
                    a.changed = time.monotonic()
                    if a.cancel.is_set():
                        a.state = "cancelled"
                    for file in ["upload.bin"] + (
                        [] if a.state in ("ready", "queued") else ["input.mp4"]
                    ):
                        try:
                            (a.folder / file).unlink(missing_ok=True)
                        except OSError:
                            pass

    def run(self, a):
        ctx = mp.get_context("spawn")
        recv, send = ctx.Pipe(False)
        proc = ctx.Process(target=process, args=(a.folder, a.settings, send, a.cancel))
        proc.start()
        send.close()
        final = "failed", "主机处理进程已退出"
        deadline = time.monotonic() + 1800
        try:
            while True:
                if a.cancel.is_set():
                    deadline = min(deadline, time.monotonic() + 3)
                if time.monotonic() > deadline:
                    break
                if not recv.poll(0.25):
                    if not proc.is_alive():
                        break
                    continue
                try:
                    stage, data = recv.recv()
                except EOFError:
                    break
                if stage in ("tracking", "rendering"):
                    with self.lock:
                        if not a.cancel.is_set():
                            a.state, a.progress = stage, data
                else:
                    final = stage, data
                    break
        finally:
            recv.close()
            proc.join(1)
            if proc.is_alive():
                proc.terminate()
                proc.join(2)
            proc.close()
        with self.lock:
            stage, value = final
            if a.cancel.is_set():
                stage = "cancelled"
            if stage == "ready":
                a.info = value
            elif stage == "done":
                a.output = value
                a.progress = 100
            elif stage == "failed":
                a.error = value
            a.state = stage

    def shutdown(self):
        self.stop.set()
        with self.lock:
            for a in self.items.values():
                a.cancel.set()
        self.thread.join(9)
        self.tmp.cleanup()
