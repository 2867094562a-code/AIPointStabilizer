"""Streaming similarity tracking. Coordinates in normalized screen space at the UI boundary."""

import hashlib
import os
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import cv2 as cv
import numpy as np

cv.setNumThreads(min(6, os.cpu_count() or 2))
cv.ocl.setUseOpenCL(False)
MODEL = Path(os.getenv("LOCALAPPDATA", Path.home())) / "AIPointStabilizer" / "vit.onnx"
URL = "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_tracking_vittrack/object_tracking_vittrack_2023sep.onnx"
SHA = "2990f0b7cd44d92afa48cd97db6de7be113fc1d9594fddb74e2725c10478e91d"


def model():
    if not MODEL.exists():
        MODEL.parent.mkdir(exist_ok=True, parents=True)
        with urllib.request.urlopen(URL, timeout=40) as r:
            b = r.read(800000)
        if hashlib.sha256(b).hexdigest() != SHA:
            raise ValueError("模型下载校验失败")
        MODEL.write_bytes(b)
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != SHA:
        raise ValueError("模型校验失败 " + str(MODEL))
    return str(MODEL)


def probe(path):
    c = cv.VideoCapture(path)
    try:
        ok, f = c.read()
        if not ok:
            raise ValueError("无法解码视频")
        n, fps = int(c.get(cv.CAP_PROP_FRAME_COUNT)), c.get(cv.CAP_PROP_FPS)
        if n < 1 or not fps > 0:
            raise ValueError("无法读取帧率或长度")
        return n, fps, f.shape[1], f.shape[0]
    finally:
        c.release()


def corners(img, region=None):
    mask = None
    if region is not None:
        mask = np.zeros_like(img)
        x, y, w, h = region
        mask[y : y + h, x : x + w] = 255
    p = cv.goodFeaturesToTrack(img, 280, 0.012, 9, mask=mask)
    return np.empty((0, 2), np.float32) if p is None else p.reshape(-1, 2)


def flow(a, b, p):
    if not len(p):
        return p, np.zeros(0, bool)
    q, s, _ = cv.calcOpticalFlowPyrLK(a, b, p, None, winSize=(23, 23), maxLevel=3)
    z, t, _ = cv.calcOpticalFlowPyrLK(b, a, q, None, winSize=(23, 23), maxLevel=3)
    valid = (s.ravel() > 0) & (t.ravel() > 0) & (np.linalg.norm(z - p, axis=1) < 1.4)
    return q, valid & (q >= 0).all(1) & (q < [b.shape[1], b.shape[0]]).all(1)


def fit(p, q):
    M = np.eye(3)
    if len(p) == 0:
        return M, 0
    if len(p) >= 2 and np.linalg.norm(np.ptp(p, axis=0)) > 6:
        m, s = cv.estimateAffinePartial2D(
            p, q, method=cv.RANSAC, ransacReprojThreshold=2
        )
        if m is not None and 0.85 < np.linalg.norm(m[0, :2]) < 1.18:
            M[:2] = m
            return M, int(s.sum())
    M[:2, 2] = np.median(q - p, axis=0)
    return M, len(p)


def track(path, points, box, progress=lambda x: None, width=800, product=False):
    n, fps, W, H = probe(path)
    w = max(1, round(W * min(1, width / max(W, H))))
    h = max(1, round(w * H / W))
    c = cv.VideoCapture(path)
    direct = bool(points) and not box
    anchor = np.mean(points, axis=0) if direct else np.array([0.5, 0.5])
    if box:
        anchor = np.array(box[:2]) + np.array(box[2:]) / 2
    A = anchor * [w, h]
    T = np.eye(3)
    rows = []
    prev = None
    corrections = []
    outlines = []
    depth_steps = []
    refine = bool(product and box and box[3] * h > box[2] * w)
    try:
        while True:
            ok, f = c.read()
            if not ok:
                break
            f = cv.resize(f, (w, h), interpolation=cv.INTER_AREA)
            g = cv.cvtColor(f, cv.COLOR_BGR2GRAY)
            score = 1.0
            adj = np.zeros(2)
            if prev is None:
                if box:
                    rect = tuple(map(int, np.array(box) * [w, h, w, h]))
                    if min(rect[2:]) < 10:
                        raise ValueError("请扩大选框")
                    cfg = cv.TrackerVit_Params()
                    cfg.net = model()
                    tracker = cv.TrackerVit_create(cfg)
                    tracker.init(f, rect)
                    if product:
                        from product import Landmark

                        landmark = Landmark(f, rect)
                        from shape_track import Region, outline, fuse

                        region = Region(f, rect)
                p = (
                    np.float32(np.array(points) * [w, h])
                    if direct
                    else corners(g, rect if box else None)
                )
                if direct:
                    patches = [cv.getRectSubPix(g, (25, 25), tuple(pt)) for pt in p]
            else:
                q, good = flow(prev, g, p)
                # Retry failed LK points against their original patch in a bounded window.
                if direct:
                    for j in np.flatnonzero(~good):
                        x, y = np.rint(p[j]).astype(int)
                        x0, y0 = max(0, x - 80), max(0, y - 80)
                        search = g[y0 : min(h, y + 81), x0 : min(w, x + 81)]
                        if min(search.shape) < 25 or patches[j].std() < 6:
                            continue
                        _, peak, _, pos = cv.minMaxLoc(
                            cv.matchTemplate(search, patches[j], cv.TM_CCOEFF_NORMED)
                        )
                        if peak > 0.82:
                            good[j] = True
                            q[j] = (x0 + pos[0] + 12, y0 + pos[1] + 12)
                M, count = fit(p[good], q[good])
                score = count / max(1, len(p))
                if not direct and count < 4:
                    M = np.eye(3)
                    score = 0
                T = M @ T
                if box:
                    found, r = tracker.update(f)
                    if product:
                        predicted = (T @ [*A, 1])[:2]
                        vit_center = (
                            np.array(r[:2]) + np.array(r[2:]) / 2 if found else None
                        )
                        center, score = landmark.refine(f, predicted, vit_center, score)
                        adj = center - predicted
                        T[:2, 2] += adj
                        wh = landmark.wh
                        upper = np.clip(center - wh / 2, 0, [w, h] - wh)
                        rect = tuple(map(int, [*upper, *wh]))
                    elif found:
                        rect = r
                        center = np.array(r[:2]) + np.array(r[2:]) / 2
                        weight = 0.18 if score > 0.45 else 1.0
                        T[:2, 2] += weight * (center - (T @ [*A, 1])[:2])
                        score = max(score, float(tracker.getTrackingScore()))
                    p = corners(g, rect)
                elif direct:
                    p = cv.transform(p[None], M[:2])[0]
                    p[good] = q[good]
                else:
                    p = corners(g)
            if product:
                corrections.append(adj)
                # Estimate depth from the visible body, independently of lid rotation.
                dz = np.nan
                if prev is not None and region.wh[1] > region.wh[0] and outlines[-1]:
                    cx, cy = outlines[-1][:2]
                    rw, rh = region.wh * [1.26, 0.81]
                    area = tuple(
                        map(int, [max(0, cx - rw / 2), max(0, cy - rh / 2), rw, rh])
                    )
                    lp = corners(prev, area)
                    lq, ok_depth = flow(prev, g, lp)
                    D, num = fit(lp[ok_depth], lq[ok_depth])
                    if num >= 5:
                        dz = np.clip(np.log(np.linalg.norm(D[0, :2])), -0.024, 0.024)
                depth_steps.append(dz)
            prev = g
            xy = (T @ [*A, 1])[:2]
            if product:
                outlines.append(outline(f, xy, region))
            rows.append(
                [
                    *xy,
                    np.arctan2(T[1, 0], T[0, 0]),
                    np.log(max(1e-6, np.linalg.norm(T[:2, 0]))),
                    score,
                ]
            )
            if len(rows) % 4 == 0:
                progress(len(rows) / n * (0.72 if refine else 1))
        if len(rows) < max(1, n - 1):
            raise ValueError("视频提前结束，请先转为恒定帧率 MP4")
        rows = np.array(rows)
        if product:
            offset = np.cumsum(corrections, axis=0)
            rows[:, :2] += (
                cv.GaussianBlur(offset, (1, 31), 4, borderType=cv.BORDER_REPLICATE)
                - offset
            )
            rows = fuse(rows, outlines, fps)
            dz = np.asarray(depth_steps)
            if np.isfinite(dz).mean() > 0.7:
                from shape_track import blur

                depth = np.cumsum(
                    np.where(
                        np.isfinite(dz), dz, np.diff(rows[:, 3], prepend=rows[0, 3])
                    )
                )
                residual = depth - rows[:, 3]
                rows[:, 3] += residual - blur(residual, max(1, fps * 0.25))
            if refine and len(rows) > 12:
                c.release()
                refine_body(path, rows, [w, h], fps, region.wh, progress)
        return rows, [w, h]
    finally:
        c.release()


def refine_body(path, rows, size, fps, wh, progress):
    """Estimate residual scale and roll on a stabilized proxy for tall products."""
    from shape_track import blur

    ms, z = transforms(rows, size, fps, 100, 70, 100, 119, True, True, True, True, True)
    prev = None
    center = rows[0, :2]
    motion = np.zeros((len(rows), 2))
    cap = cv.VideoCapture(path)
    try:
        for i, m in enumerate(ms):
            ok, bgr = cap.read()
            if not ok:
                return
            g = cv.cvtColor(
                cv.resize(bgr, tuple(size), interpolation=cv.INTER_AREA),
                cv.COLOR_BGR2GRAY,
            )
            curr = warp(g, m, size)
            if i:
                estimates = []
                for fraction in (1.0, 0.88):
                    extent = wh * z * [1.38 * fraction, 0.88 * fraction]
                    area = tuple(
                        map(int, [*np.maximum(0, center - extent / 2), *extent])
                    )
                    a = corners(prev, area)
                    b, good = flow(prev, curr, a)
                    fit_m, num = fit(a[good], b[good])
                    if num >= 6 and num >= 0.48 * good.sum():
                        estimates.append(
                            [
                                np.log(np.linalg.norm(fit_m[0, :2])),
                                np.arctan2(fit_m[1, 0], fit_m[0, 0]),
                            ]
                        )
                if estimates:
                    motion[i] = np.clip(np.mean(estimates, axis=0), -0.02, 0.02)
            center = m @ np.r_[rows[i, :2], 1]
            prev = curr
            if i % 4 == 0:
                progress(0.72 + 0.28 * (i + 1) / len(rows))
    finally:
        cap.release()
    path = np.cumsum(motion, axis=0)
    residual = np.clip(path - blur(path, max(1, fps * 0.2)), -0.018, 0.018)
    rows[:, 3] += 0.94 * residual[:, 0]
    rows[:, 2] += 0.70 * residual[:, 1]


def transforms(
    rows,
    size,
    fps,
    strength=85,
    smooth=55,
    keep=40,
    zoom=115,
    lock=False,
    rotate=True,
    scale=False,
    crop=True,
    product=False,
    profile="",
):
    x = rows[:, :4].copy()
    x[:, 2] = np.unwrap(x[:, 2])
    # Isolated low confidence frames are interpolated before filtering.
    good = np.flatnonzero(rows[:, 4] >= 0.35)
    if len(good):
        for j in range(4):
            x[:, j] = np.interp(np.arange(len(x)), good, x[good, j])
    sigma = max(0.5, fps * smooth / 180)
    y = cv.GaussianBlur(
        x, (1, 2 * int(3 * sigma) + 1), sigma, borderType=cv.BORDER_REPLICATE
    )
    target = x[0] if lock else y * keep / 100 + x[0] * (1 - keep / 100)
    if product and lock:
        target = target.copy()
        target[:2] = (x[:, :2].max(0) + x[:, :2].min(0)) / 2
        target[0] = np.clip(target[0], size[0] * 0.47, size[0] * 0.53)
        # Preserve slow orbit/approach, cancel fast roll and changes in apparent depth.
        from shape_track import blur

        target[2:] = 0
        target = np.broadcast_to(target, x.shape).copy()
        target[:, 2:] = blur(x[:, 2:], max(1, fps * smooth / 145))
    d = (target - x) * strength / 100
    if profile == "横移跟拍":
        d[:, 0] *= 0.24
    if product:
        d[:, 2] = np.clip(d[:, 2], -0.07, 0.07)
        d[:, 3] = np.clip(d[:, 3], -0.09, 0.09)
    a = d[:, 2] if rotate else np.zeros(len(x))
    k = np.exp(np.clip(d[:, 3], -0.6, 0.6)) if scale else np.ones(len(x))
    C, S = np.cos(a) * k, np.sin(a) * k
    L = np.stack([C, -S, S, C], 1).reshape(-1, 2, 2)
    half = np.array(size) / 2
    offset = x[:, :2] + d[:, :2] - half - np.einsum("nij,nj->ni", L, x[:, :2] - half)
    if crop:
        from shape_track import constrain

        return constrain(
            L, offset, size, fps, zoom / 100, product, product and profile == "商品环绕"
        )
    return np.concatenate([L, (half + offset - L @ half)[:, :, None]], axis=2), 1.0


def matrix(m, size, W, H):
    ratio = np.array([W, H]) / size
    return m * ratio[:, None] / np.r_[ratio, 1]


def edge_maps(affine, W, H):
    """Smoothly compress only the outer bands that would leave the source.
    A quadratic falloff has zero slope where the rigid interior starts.
    """
    inv = cv.invertAffineTransform(affine)
    hi = np.array([W - 1, H - 1])
    lower = np.minimum(inv[:, :2], 0) @ hi + inv[:, 2]
    upper = np.maximum(inv[:, :2], 0) @ hi + inv[:, 2]
    if (lower >= -0.01).all() and (upper <= hi + 0.01).all():
        return None
    maps = []
    x = np.arange(W, dtype=np.float32)
    y = np.arange(H, dtype=np.float32)[:, None]
    for i, (a, b, c) in enumerate(inv.astype(np.float32)):
        coord = a * x + b * y + c
        band = max(2.0, (upper[i] - lower[i]) * 0.275)
        if lower[i] < 0:
            shift = np.maximum(0, 1 - (coord - float(lower[i])) / band)
            coord += min(-lower[i], 0.45 * band) * shift * shift
        if upper[i] > hi[i]:
            shift = np.maximum(0, 1 - (float(upper[i]) - coord) / band)
            coord -= min(upper[i] - hi[i], 0.45 * band) * shift * shift
        maps.append(np.clip(coord, 0, float(hi[i])))
    return maps


def warp(f, m, size):
    H, W = f.shape[:2]
    affine = matrix(m, size, W, H)
    maps = edge_maps(affine, W, H)
    if maps is None:
        return cv.warpAffine(f, affine, (W, H), borderMode=cv.BORDER_REPLICATE)
    return cv.remap(f, *maps, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)


def export(src, out, ms, size, progress=lambda x: None):
    if not shutil.which("ffmpeg"):
        raise RuntimeError("导出需要 FFmpeg，请安装后重启程序")
    n, fps, w, h = probe(src)
    if Path(out).resolve() == Path(src).resolve():
        raise ValueError("请选择不同的输出文件")
    c = cv.VideoCapture(src)
    try:
        with tempfile.TemporaryDirectory(dir=Path(out).parent) as folder:
            dest = str(Path(folder) / "render.mp4")
            cmd = [
                "ffmpeg",
                "-loglevel",
                "error",
                "-nostdin",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "-s",
                f"{w}x{h}",
                "-r",
                str(fps),
                "-i",
                "pipe:0",
                "-i",
                src,
                "-map",
                "0:v",
                "-map",
                "1:a:0?",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                dest,
            ]
            with tempfile.TemporaryFile() as log:
                p = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    for i, m in enumerate(ms):
                        ok, f = c.read()
                        if not ok:
                            raise ValueError("解码中断")
                        p.stdin.write(warp(f, m, size).tobytes())
                        progress((i + 1) / len(ms))
                    p.stdin.close()
                    if p.wait():
                        raise BrokenPipeError()
                except BrokenPipeError:
                    log.seek(0)
                    raise RuntimeError(log.read().decode(errors="replace")[-500:])
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()
                    if not p.stdin.closed:
                        p.stdin.close()
            os.replace(dest, out)
    finally:
        c.release()
