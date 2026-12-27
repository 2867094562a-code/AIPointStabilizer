"""Streaming similarity tracking. Coordinates in normalized screen space at the UI boundary."""

import hashlib
import itertools
import os
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import cv2 as cv
import numpy as np

from stabilize import trend, shock_weight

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


def camera_shift(p, q, M, count, center):
    """Refine only the translation at the image centre on broad consensus.

    RANSAC can switch abruptly between depth layers in a tracking shot.
    Three robust fits soften that switch. Keep its original roll and scale
    for rendering, and avoid extrapolating from a tight cluster of points.
    """
    if count < max(12, 0.6 * len(p)) or np.any(np.ptp(p, axis=0) < 0.55 * center):
        return np.zeros(2)
    x, y = (p - center).T
    u, v = (q - p).T
    original = M[:2, :2] @ center + M[:2, 2] - center
    shift = original
    zoom, roll = M[0, 0] - 1, M[1, 0]
    for _ in range(3):
        dx = u - shift[0] - zoom * x + roll * y
        dy = v - shift[1] - roll * x - zoom * y
        weight = 1 / np.sqrt(1 + (dx * dx + dy * dy) / (1.4**2))
        weight /= weight.sum()
        ax, ay, au, av = (a @ weight for a in (x, y, u, v))
        norm = (x * x + y * y) @ weight - ax * ax - ay * ay
        if norm < 50:
            return np.zeros(2)
        zoom = ((x * u + y * v) @ weight - ax * au - ay * av) / norm
        roll = ((x * v - y * u) @ weight - ax * av + ay * au) / norm
        shift = np.array([au - zoom * ax + roll * ay, av - roll * ax - zoom * ay])
    change = shift - original
    return change if np.linalg.norm(change) <= 1.4 else np.zeros(2)


def scene_depth(a, b):
    """Fallback for a small/occluded target. Require broad image support."""
    h, w = a.shape
    if max(h, w) > 480:
        size = (round(w * 480 / max(w, h)), round(h * 480 / max(w, h)))
        a, b = (cv.resize(f, size, interpolation=cv.INTER_AREA) for f in (a, b))
    p = cv.goodFeaturesToTrack(a, 100, 0.015, 11)
    if p is None or len(p) < 12:
        return 0.0
    p = p.reshape(-1, 2)
    q, ok = flow(a, b, p)
    if ok.sum() < 10:
        return 0.0
    m, inliers = cv.estimateAffinePartial2D(p[ok], q[ok], ransacReprojThreshold=1.4)
    if m is None or inliers.sum() < max(10, 0.50 * ok.sum()):
        return 0.0
    span = np.ptp(p[ok][inliers.ravel() != 0], axis=0)
    step = np.linalg.norm(m[0, :2])
    if min(span / a.shape[::-1]) < 0.28 or not 0.935 < step < 1.07:
        return 0.0
    return np.log(step)


def box_depth(p, q, m):
    """Only compensate the scale supported along both local axes.

    During an orbit a lamp or a box face can widen without growing taller.
    A similarity fit alone interprets that shear as camera push/pull.
    """
    inside = np.linalg.norm(q - (p @ m[:2, :2].T + m[:2, 2]), axis=1) < 2.0
    if np.count_nonzero(inside) < 8:
        return None
    a, b = p[inside].astype(float), q[inside].astype(float)
    a -= a.mean(0)
    b -= b.mean(0)
    cov = a.T @ a
    if np.linalg.eigvalsh(cov)[0] < len(a) * 20:
        return None
    stretch = np.linalg.svd(np.linalg.solve(cov, a.T @ b), compute_uv=False)
    if stretch[0] > 1.12 or stretch[1] < 0.89:
        return None
    hi, lo = np.log(stretch)
    step = np.log(np.linalg.norm(m[0, :2]))
    if hi - lo < 0.003:
        return step
    # Shrink an ambiguous estimate toward the common part of both scales.
    common = max(lo, 0) + min(hi, 0)
    trust = np.clip((0.011 - (hi - lo)) / 0.008, 0, 1)
    return trust * step + (1 - trust) * common


def local_motion(prev, gray, p, q, good, M):
    """Measure roll/depth near manual points without moving a selected anchor."""
    if not good.any():
        return M
    a, b = p[good], q[good]
    origin = a.mean(0)
    radius = np.clip(0.65 * np.ptp(a, axis=0) + min(gray.shape) * 0.14, 34, 115)
    x, y = np.maximum(0, origin - radius).astype(int)
    pts = corners(prev, (x, y, *np.ceil(2 * radius).astype(int)))
    if len(pts) < 5:
        return M if len(a) > 2 else fit(a[:1], b[:1])[0]
    other, ok = flow(prev, gray, pts)
    measured, num = fit(pts[ok], other[ok])
    if num < 5 or num < 0.55 * ok.sum() or np.linalg.norm(np.ptp(pts[ok], axis=0)) < 24:
        return M if len(a) > 2 else fit(a[:1], b[:1])[0]
    offset = b - a @ measured[:2, :2].T
    if np.linalg.norm(np.median(offset, axis=0) - measured[:2, 2]) > 3.5:
        return M
    measured[:2, 2] = np.median(offset, axis=0)
    return measured


def _frames(cap, w, h, start, back, low):
    # Decode forward within bounded blocks. Avoid seeking once per reversed frame.
    def read():
        ok, f = cap.read()
        if ok:
            return cv.resize(f, (w, h), interpolation=cv.INTER_AREA)

    if not back:
        if start and not cap.set(cv.CAP_PROP_POS_FRAMES, start):
            raise ValueError("无法定位跟踪帧")
        while (f := read()) is not None:
            yield f
        return
    block = max(2, min(64, 48 * 1024**2 // (w * h * 3)))
    end = start + 1
    while end > low:
        begin = max(low, end - block)
        if not cap.set(cv.CAP_PROP_POS_FRAMES, begin):
            raise ValueError("无法定位跟踪帧")
        buf = [read() for _ in range(begin, end)]
        if any(f is None for f in buf):
            raise ValueError("回溯解码失败，请检查原片")
        yield from reversed(buf)
        end = begin


def interval(cut, n, fps):
    lo = max(0, min(n - 1, round(cut["start"] * fps)))
    hi = min(n, max(lo + 1, round(cut["end"] * fps)))
    return lo, hi


def track(
    path,
    points,
    box,
    progress=lambda x: None,
    width=800,
    product=False,
    anchor=0,
    span=None,
    cached=None,
):
    n, fps, W, H = probe(path)
    lo, hi = span or (0, n)
    if not 0 <= lo < hi <= n:
        raise ValueError("片段范围错误")
    if not (points or box):
        anchor = lo
    if not lo <= anchor < hi:
        raise ValueError("请在保留片段内重新选取目标")
    if width == 480:
        # Only persist a temporary low-resolution copy of the retained frames.
        with tempfile.TemporaryDirectory(prefix="ai-point-proxy-") as folder:
            proxy = str(Path(folder) / "proxy.avi")
            k = min(1, 480 / max(W, H))
            size = tuple(max(2, 2 * round(d * k / 2)) for d in (W, H))
            out = cv.VideoWriter(proxy, cv.VideoWriter_fourcc(*"MJPG"), fps, size)
            if not out.isOpened():
                raise ValueError("无法创建跟踪代理")
            use_cache = cached is not None and len(cached) >= hi
            cap = None if use_cache else cv.VideoCapture(path)
            try:
                if cap is not None and lo and not cap.set(1, lo):
                    raise ValueError("无法定位代理入点")
                for i in range(lo, hi):
                    frame = (
                        cv.imdecode(cached[i], cv.IMREAD_COLOR)
                        if use_cache
                        else cap.read()[1]
                    )
                    if frame is None:
                        raise ValueError("生成代理时读取失败")
                    out.write(cv.resize(frame, size, interpolation=cv.INTER_AREA))
                    if (i - lo) % 4 == 0:
                        progress(0.25 * (i - lo) / (hi - lo))
            finally:
                out.release()
                if cap is not None:
                    cap.release()
            rows, size = track(
                proxy,
                points,
                box,
                lambda x: progress(0.25 + 0.75 * x),
                800,
                product,
                anchor - lo,
            )
            if len(rows) != hi - lo:
                raise ValueError("代理帧数不完整，请检查磁盘空间")
    else:
        refine = product and box and box[3] * H > box[2] * W
        rate = 0.72 if refine else 1
        split = (anchor - lo + 1) / (hi - lo + 1) if anchor > lo else 0
        meta = (fps, W, H, lo, hi)
        if anchor > lo:
            left, _, left_caps, left_rigid = _pass(
                path,
                points,
                box,
                lambda v: progress(v * split * rate),
                width,
                product,
                anchor,
                True,
                meta,
            )
        rows, size, caps, rigid = _pass(
            path,
            points,
            box,
            lambda v: progress((split + v * (1 - split)) * rate),
            width,
            product,
            anchor,
            False,
            meta,
        )
        if anchor > lo:
            left[:, :4] += rows[0, :4] - left[0, :4]
            rows = np.vstack((left[:0:-1], rows))
            caps = left_caps[:0:-1] + caps
            rigid = rigid and left_rigid
        if box:
            from boxtrack import apply_cap

            if rigid or apply_cap(rows, caps, fps, anchor - lo):
                refine = False
        if refine and len(rows) > 12:
            refine_body(path, rows, size, fps, np.array(box[2:]) * size, progress, lo)
    progress(1)
    # Keep source-frame indices for playback, edits and export. Excluded frames
    # are identity transforms and never contribute to smoothing or auto crop.
    if len(rows) != hi - lo:
        raise ValueError("片段帧数不完整，请检查视频")
    if lo or hi < n:
        rows = np.pad(rows, ((lo, n - hi), (0, 0)), mode="constant")
    return rows, size


def _pass(path, points, box, progress, width, product, start, back, meta):
    fps, W, H, lo, hi = meta
    n = start - lo + 1 if back else hi - start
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
    caps = []
    surface_count = 0
    outlines = []
    depth_steps = []
    zoom_steps = [0.0]
    try:
        for f in itertools.islice(_frames(c, w, h, start, back, lo), n):
            g = cv.cvtColor(f, cv.COLOR_BGR2GRAY)
            score = 1.0
            adj = np.zeros(2)
            if prev is None:
                if box:
                    rect = tuple(map(int, np.array(box) * [w, h, w, h]))
                    if min(rect[2:]) < 8:
                        raise ValueError("请扩大选框")
                    from boxtrack import BoxTracker, smooth_boxes

                    target = BoxTracker(f, g, A, np.array(box[2:]) * [w, h], None)
                    # A validated lid or broad coloured surface is a stronger
                    # reference than a detector rectangle during a close orbit.
                    # It also avoids the model download on the fast path.
                    if target.mark.pose is None and target.features(g) is None:
                        try:
                            cfg = cv.TrackerVit_Params()
                            cfg.net = model()
                            tracker = cv.TrackerVit_create(cfg)
                            tracker.init(f, rect)
                            target.vit = tracker
                        except (OSError, cv.error, ValueError, AttributeError):
                            pass
                    if product:
                        from shape_track import Region, outline, fuse

                        region = Region(
                            f, tuple(map(int, np.array(box) * [w, h, w, h]))
                        )
                if not box and not direct:
                    p = corners(g)
                if direct:
                    p = np.float32(np.array(points) * [w, h])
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
                if box and count >= 4:
                    # Sparse or clustered inliers can translate a box, but cannot
                    # reliably measure its depth or roll. Preserve centre motion.
                    point = target.center
                    mapped = M[:2, :2] @ point + M[:2, 2]
                    spread = np.linalg.norm(np.ptp(p[good], axis=0)) / np.linalg.norm(
                        target.size
                    )
                    step = np.linalg.norm(M[0, :2])
                    if (
                        spread < 0.30
                        or score < 0.35
                        or (count < 7 and (not 0.97 < step < 1.03 or score < 0.65))
                        or not 0.915 < step < 1.09
                    ):
                        M[:2, :2] = np.eye(2)
                        M[:2, 2] = mapped - point
                if not direct and not box and count >= 12:
                    M[:2, 2] += camera_shift(p[good], q[good], M, count, A)
                if not direct and count < 4:
                    M = np.eye(3)
                    score = 0
                if direct:
                    M = local_motion(prev, g, p, q, good, M)
                Tprev = T
                T = M @ T
                if box:
                    use_local = (
                        count >= 10
                        and score >= 0.55
                        and min(target.size) > 42
                        and spread > 0.36
                    )
                    center, score, reliable = target.advance(f, g, M, score, count)
                    if not product:
                        local = (
                            box_depth(p[good], q[good], M)
                            if reliable and score >= 0.35 and use_local
                            else None
                        )
                        zoom_steps.append(
                            local if local is not None else scene_depth(prev, g)
                        )
                    if not reliable or score < 0.35:
                        T = Tprev.copy()
                    predicted = (T @ [*A, 1])[:2]
                    adj = center - predicted
                    T[:2, 2] += adj
                elif direct:
                    p = cv.transform(p[None], M[:2])[0]
                    p[good] = q[good]
                else:
                    p = corners(g)
            if box:
                surface = target.features(g)
                if surface is not None:
                    p = surface
                    surface_count += 1
                else:
                    p = corners(g, target.rect(g.shape))
                corrections.append(adj)
                caps.append(target.mark.pose)
            if product:
                # Estimate depth from the visible body, independently of lid rotation.
                dz = np.nan
                if (
                    prev is not None
                    and region.wh[1] > region.wh[0]
                    and outlines[-1]
                    and target.mark.pose is None
                    and surface is None
                ):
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
                outlines.append(
                    outline(f, xy, region)
                    if target.mark.pose is None and surface is None
                    else None
                )
            rows.append(
                [
                    *xy,
                    np.arctan2(T[1, 0], T[0, 0]),
                    np.log(max(1e-6, np.linalg.norm(T[:2, 0]))),
                    score,
                    *(target.scale if box else []),
                ]
            )
            if len(rows) % 4 == 0:
                progress(len(rows) / n)
        if len(rows) < max(1, n - 1):
            raise ValueError("视频提前结束，请先转为恒定帧率 MP4")
        rows = np.array(rows)
        rigid = surface_count >= 0.85 * len(rows) and np.mean(rows[:, 4] >= 0.35) > 0.95
        if box:
            smooth_boxes(
                rows, corrections, fps, max(target.base) < 40, rigid, target.spot.active
            )
            if not product:
                rows[:, 3] = np.cumsum(zoom_steps)
        if product and not rigid:
            # Outline fusion measures roll/depth. Respect the user's chosen centre.
            pos = rows[:, :2].copy()
            rows = fuse(rows, outlines, fps)
            rows[:, :2] = pos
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
        return rows, [w, h], caps, rigid
    finally:
        c.release()


def refine_body(path, rows, size, fps, wh, progress, start=0):
    """Estimate residual scale and roll on a stabilized proxy for tall products."""
    from shape_track import blur

    ms, z = transforms(rows, size, fps, 100, 70, 100, 119, True, True, True, True, True)
    prev = None
    center = rows[0, :2]
    motion = np.zeros((len(rows), 2))
    cap = cv.VideoCapture(path)
    try:
        if start and not cap.set(1, start):
            return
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
    anchor=0,
    span=None,
):
    if span and tuple(span) != (0, len(rows)):
        lo, hi = span
        data, z = transforms(
            rows[lo:hi],
            size,
            fps,
            strength,
            smooth,
            keep,
            zoom,
            lock,
            rotate,
            scale,
            crop,
            product,
            profile,
            max(0, anchor - lo),
        )
        full = np.tile(np.eye(3)[:2], (len(rows), 1, 1))
        full[lo:hi] = data
        return full, z
    if strength == 0:
        return np.tile(np.eye(3)[:2], (len(rows), 1, 1)), 1.0
    x = rows[:, :4].copy()
    x[:, 2] = np.unwrap(x[:, 2])
    # Isolated low confidence frames are interpolated before filtering.
    good = np.flatnonzero(rows[:, 4] >= 0.35)
    if len(good):
        # Box depth also has independent scene measurements across occlusions.
        for j in range(3 if rows.shape[1] == 7 and not product else 4):
            x[:, j] = np.interp(np.arange(len(x)), good, x[good, j])
    if (
        profile == "急抖修复"
        and not lock
        and rows.shape[1] == 5
        and np.allclose(x[0, :2], np.asarray(size) / 2)
    ):
        # Recover translation measured at a fixed image centre. A virtual
        # landmark can leave the frame during long, parallax-heavy pans.
        center = np.asarray(size) / 2
        q = x[:, :2] - center
        angle, logz = np.diff(x[:, 2:4], axis=0).T
        k = np.exp(np.clip(logz, -0.2, 0.2))[:, None]
        moved = k * (
            q[:-1] * np.cos(angle)[:, None]
            + q[:-1, ::-1] * [-1, 1] * np.sin(angle)[:, None]
        )
        x[1:, :2] = center + np.cumsum(q[1:] - moved, axis=0)
    sigma = max(0.5, fps * smooth / 180)
    target = x[min(anchor, len(x) - 1)]
    if product and lock:
        target = target.copy()
        target[:2] = (x[:, :2].max(0) + x[:, :2].min(0)) / 2
        target[0] = np.clip(target[0], size[0] * 0.47, size[0] * 0.53)
        # Preserve slow orbit/approach, cancel fast roll and changes in apparent depth.
        target = np.broadcast_to(target, x.shape).copy()
        target[:, 2:] = trend(x[:, 2:], max(1, min(fps * 0.22, fps * smooth / 145)))
    # Preserve the selected pose for a static shot. In follow modes local
    # perspective change is not a request to rotate the whole frame.
    if not lock:
        target = trend(x, sigma) * keep / 100 + x[0] * (1 - keep / 100)
    d = (target - x) * strength / 100
    if (
        lock
        and not product
        and profile != "定机位"
        and keep > 0
        and np.ptp(x[:, 2]) > 0.07
    ):
        d[:, 2] = np.clip(
            (trend(x[:, 2], min(sigma, fps * 0.18)) - x[:, 2]) * strength / 100,
            -0.07,
            0.07,
        )
    if scale and lock and not product and profile != "定机位":
        # Keep intentional pushes. Suppress fast breathing around the slow trend.
        slow = trend(x[:, 3], max(0.85, min(sigma, fps * 0.19)))
        if np.ptp(slow) < 0.035 and np.ptp(x[:, 3]) < 0.145:
            slow[:] = x[min(anchor, len(x) - 1), 3]
        d[:, 3] = np.clip((slow - x[:, 3]) * strength / 100, -0.075, 0.075)
    if profile == "急抖修复":
        if lock:
            # Balance the available margin for the chosen subject.
            mid = (x[:, :2].max(0) + x[:, :2].min(0)) / 2
            d[:, :2] = (mid - x[:, :2]) * strength / 100
        else:
            # Preserve long pans while smoothing an impact over a wider window.
            impact = shock_weight(x[:, :2], size, fps)[:, None]
            hard = trend(x[:, :2], max(1, sigma * 1.32))
            d[:, :2] += impact * (hard - trend(x[:, :2], sigma)) * strength / 100
    if profile == "推拉防抖":
        if not lock:
            d[:, :2] *= 0.45
        d[:, 3] = np.clip(
            (trend(x[:, 3], sigma) - x[:, 3]) * strength / 100, -0.075, 0.075
        )
    if profile == "云台步行" and not lock:
        # Keep the direction of a deliberate pan. Vertical travel is more
        # affected by footsteps than horizontal travel on a gimbal.
        d[:, 0] *= 0.45 + 0.55 * shock_weight(x[:, :2], size, fps)
        d[:, 1] = (trend(x[:, 1], max(sigma, fps * 0.33)) - x[:, 1]) * strength / 100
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


def trail_points(points, transforms):
    """Project each history sample with that frame's own stabilization."""
    if transforms is None:
        return points
    return np.einsum("nij,nj->ni", transforms[:, :, :2], points) + transforms[:, :, 2]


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
