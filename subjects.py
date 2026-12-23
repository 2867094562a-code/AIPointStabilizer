"""On-demand subject proposals from a single reference frame, in normalized coordinates."""

from pathlib import Path
import cv2 as cv
import numpy as np


def candidates(frame):
    scale = min(1, 480 / max(frame.shape[:2]))
    f = cv.resize(frame, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    h, w = f.shape[:2]
    gray = cv.cvtColor(f, cv.COLOR_BGR2GRAY)
    found = []

    def add(kind, x, y, b, d, boost=1):
        area = b * d / (w * h)
        if min(b, d) < max(12, 0.045 * min(h, w)) or not 0.005 < area < 0.65:
            return
        cost = ((x + b / 2) / w - 0.5) ** 2 + ((y + d / 2) / h - 0.45) ** 2
        if cost > 0.205:
            return
        pad = max(3, min(b, d) * 0.055)
        a, t = max(0, x - pad), max(0, y - pad)
        box = [
            a / w,
            t / h,
            (min(w, x + b + pad) - a) / w,
            (min(h, y + d + pad) - t) / h,
        ]
        found.append(
            (
                float(boost * min(0.14, area) ** 0.42 / (1 + 18 * cost)),
                kind,
                list(map(float, box)),
            )
        )

    # Face detection is optional on OpenCV builds without data files.
    cascade = (
        Path(getattr(getattr(cv, "data", None), "haarcascades", ""))
        / "haarcascade_frontalface_default.xml"
    )
    if cascade.is_file():
        model = cv.CascadeClassifier(str(cascade))
        if not model.empty():
            for x, y, b, d in model.detectMultiScale(gray, 1.12, 6, minSize=(24, 24)):
                add("人脸", x, y, b, d, 2.6)
    hue, sat, val = cv.split(cv.cvtColor(f, cv.COLOR_BGR2HSV))
    valid = (sat > 49) & (val > 22)
    for k in range(0, 180, 15):
        diff = np.abs(hue.astype(np.int16) - k)
        mask = np.uint8(valid & (np.minimum(diff, 180 - diff) <= 12))
        mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((7, 5), np.uint8))
        comps = cv.connectedComponentsWithStats(mask)[2][1:]
        comps = [
            tuple(map(int, c))
            for c in comps
            if c[4] > 0.003 * h * w and c[4] > 0.24 * c[2] * c[3]
        ]
        for x, y, b, d, mass in comps:
            if x == 0 or y == 0 or x + b >= w or y + d >= h:
                continue
            name = (
                "瓶盖 / 标签"
                if b > d * 1.42
                else "包装主体"
                if d > b * 1.15
                else "色彩主体"
            )
            add(name, x, y, b, d, 1.38 if mass > 0.48 * b * d else 1)
            for a, t, c, r, n in comps:
                if (
                    y + d <= t < y + d + 0.65 * max(d, r)
                    and abs(x + b / 2 - a - c / 2) < min(b, c) * 0.45
                    and 0.55 < c / b < 1.8
                ):
                    left = min(x, a)
                    add("包装主体", left, y, max(a + c, x + b) - left, t + r - y, 1.9)
    edges = cv.morphologyEx(
        cv.Canny(gray, 48, 125), cv.MORPH_CLOSE, np.ones((5, 5), np.uint8)
    )
    for c in cv.findContours(edges, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)[0]:
        x, y, b, d = cv.boundingRect(c)
        if cv.contourArea(c) > 0.52 * b * d:
            add("轮廓主体", x, y, b, d, 0.88)
    picks = []
    for _, kind, box in sorted(found, reverse=True):
        x, y, b, d = box

        def same(other):
            a, t, c, r = other
            shared = max(0, min(x + b, a + c) - max(x, a)) * max(
                0, min(y + d, t + r) - max(y, t)
            )
            return shared > 0.56 * (b * d + c * r - shared)

        if not any(same(p["box"]) for p in picks):
            picks.append(dict(name=kind, box=[round(z, 7) for z in box]))
        if len(picks) == 5:
            break
    return picks
