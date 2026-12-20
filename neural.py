"""Isolated ncnn RIFE-4.6 worker. Only low-resolution motion fields cross the pipe."""

import hashlib
import multiprocessing as mp
import os
import tempfile
import urllib.request
from pathlib import Path
import cv2 as cv
import numpy as np

ROOT = Path(os.getenv("LOCALAPPDATA", Path.home())) / "AIPointStabilizer" / "rife-v4.6"
URL = "https://raw.githubusercontent.com/nihui/rife-ncnn-vulkan/a7532fc3f9f8f008cd6eecd6f2ffe2a9698e0cf7/models/rife-v4.6/"
FILES = {
    "flownet.bin": "f334ed2260149ce0188a6dcf049844e8b0cdd912e01cbcfb63553157d2508958",
    "flownet.param": "724569596bcd1e7b9fa50455c604777ebed99746d2ef40aa86e31b5725f1053c",
}


def ensure(root):
    root.mkdir(parents=True, exist_ok=True)
    for name, sha in FILES.items():
        path = root / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
            continue
        with urllib.request.urlopen(URL + name, timeout=25) as f:
            b = f.read(11000000)
        if hashlib.sha256(b).hexdigest() != sha:
            raise ValueError("权重校验失败")
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            f.write(b)
        os.replace(f.name, path)


def worker(conn, root, gpu, fast):
    if os.name == "nt":
        import ctypes

        # Restricted to this disposable child, never change system error reporting.
        ctypes.windll.kernel32.SetErrorMode(0x8003)
    try:
        import ncnn

        cv.setNumThreads(1)

        class Warp(ncnn.Layer):
            def __init__(self):
                super().__init__()
                self.one_blob_only = False
                self.support_inplace = False

            def forward(self, bottom, top, opt):
                im, flow = [m.numpy() for m in bottom]
                h, w = im.shape[1:]
                xy = grid(w, h) + flow.transpose(1, 2, 0)
                res = cv.remap(
                    im.transpose(1, 2, 0),
                    xy,
                    None,
                    cv.INTER_LINEAR,
                    borderMode=cv.BORDER_REPLICATE,
                )
                # ncnn.Mat borrows NumPy storage. Keep the contiguous owner alive through clone.
                arr = res.transpose(2, 0, 1).copy()
                top[0].clone_from(ncnn.Mat(arr))
                return 0

        layers = []

        def create():
            layers.append(Warp())
            return layers[-1]

        net = ncnn.Net()
        net.opt.num_threads = min(4, os.cpu_count() or 1)
        if gpu:
            if ncnn.get_gpu_count() <= 0:
                raise RuntimeError("Vulkan unavailable")
            devices = list(range(ncnn.get_gpu_count()))
            index = next(
                (i for i in devices if ncnn.get_gpu_info(i).vendor_id() == 0x10DE),
                ncnn.get_default_gpu_index(),
            )
            net.opt.use_vulkan_compute = True
            net.set_vulkan_device(index)
        else:
            net.opt.use_vulkan_compute = False
        net.register_custom_layer("rife.Warp", create, lambda obj: None)
        if net.load_param(str(root / "flownet.param")) or net.load_model(
            str(root / "flownet.bin")
        ):
            raise RuntimeError("RIFE 加载失败")
        conn.send("Vulkan" if gpu else "CPU")
        while True:
            packet = conn.recv()
            if packet is None:
                break
            a, b, t = packet
            h, w = a.shape[:2]
            with net.create_extractor() as ex:
                for j, f in enumerate((a, b)):
                    im = (
                        f[:, :, ::-1].transpose(2, 0, 1).astype(np.float32, order="C")
                        / 255
                    )
                    ex.input("in" + str(j), ncnn.Mat(im).clone())
                step = np.full((1, h, w), t, np.float32)
                ex.input("in2", ncnn.Mat(step).clone())
                parts = []
                # Intermediate outputs after the second refinement block in the pinned RIFE 4.6 graph.
                for node in ("164", "170") if fast else ("327", "332"):
                    code, r = ex.extract(node)
                    if code:
                        raise RuntimeError("RIFE 推理失败")
                    parts.append(r.numpy().copy())
                if fast:
                    parts[1] = 1 / (1 + np.exp(-np.clip(parts[1], -30, 30)))
                conn.send(np.concatenate(parts, 0))
        net.clear()
    except (EOFError, BrokenPipeError):
        pass
    except Exception as ex:
        try:
            conn.send(type(ex).__name__)
        except OSError:
            pass
    finally:
        conn.close()


def grid(w, h):
    return np.stack(
        np.meshgrid(np.arange(w, dtype="f"), np.arange(h, dtype="f")), axis=2
    )


class Neural:
    def __init__(self, w, h, fallback, root=ROOT, fast=False, backend=None):
        self.fallback = fallback
        self.reason = ""
        self.count = 0
        self.proc = None
        self.size = tuple(
            max(64, round(v * min(1, 512 / max(w, h)) / 32) * 32) for v in (w, h)
        )
        self.backend = "光流"
        self.fast = fast
        self.root = root
        self.gpu_failed = False
        self.choice = backend or os.getenv("APS_RIFE", "auto")
        try:
            ensure(root)
            if self.choice != "cpu":
                try:
                    self.start(True)
                    return
                except Exception:
                    self.gpu_failed = True
                    self.close()
            self.start(False)
        except Exception as ex:
            self.fail(ex)

    def start(self, gpu):
        context = mp.get_context("spawn")
        self.pipe, child = context.Pipe()
        self.proc = context.Process(
            target=worker, args=(child, self.root, gpu, self.fast), daemon=True
        )
        self.proc.start()
        child.close()
        result = self.pipe.recv() if self.pipe.poll(30) else None
        if result != ("Vulkan" if gpu else "CPU"):
            raise RuntimeError("运行库未启动")
        self.backend = result

    def fail(self, ex):
        self.backend = "光流"
        self.reason = f"RIFE 不可用 ({type(ex).__name__})，已切回光流"
        self.close()

    def close(self):
        if self.proc is None:
            return
        try:
            if self.proc.pid:
                try:
                    self.pipe.send(None)
                except OSError:
                    pass
                self.proc.join(2)
                if self.proc.is_alive():
                    self.proc.terminate()
                    self.proc.join(2)
        finally:
            self.pipe.close()
            self.proc = None

    def mix(self, a, b, t, i):
        if self.proc is None:
            return self.fallback.mix(a, b, t, i)
        try:
            low = [cv.resize(f, self.size, interpolation=cv.INTER_AREA) for f in (a, b)]
            if sum(cv.mean(cv.absdiff(*low))[:3]) / 3 > 42:
                return a if t < 0.5 else b
            self.pipe.send((*low, float(t)))
            if not self.pipe.poll(15):
                raise TimeoutError()
            raw = self.pipe.recv()
            if not isinstance(raw, np.ndarray) or not np.isfinite(raw).all():
                raise ValueError("无有效运动场")
            h, w = a.shape[:2]

            def warp(f, v):
                uv = cv.resize(v.transpose(1, 2, 0), (w, h))
                uv[:, :, 0] *= w / self.size[0]
                uv[:, :, 1] *= h / self.size[1]
                uv += self.fallback.xy
                return cv.remap(
                    f, uv, None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE
                )

            left = warp(a, raw[:2])
            right = warp(b, raw[2:4])
            mask = cv.resize(raw[4], (w, h))
            result = cv.blendLinear(left, right, mask, 1 - mask)
            self.count += 1
            return result
        except Exception as ex:
            if (
                self.backend == "Vulkan"
                and not self.gpu_failed
                and self.choice == "auto"
            ):
                self.gpu_failed = True
                self.close()
                try:
                    self.start(False)
                    return self.mix(a, b, t, i)
                except Exception:
                    pass
            self.fail(ex)
            return self.fallback.mix(a, b, t, i)
