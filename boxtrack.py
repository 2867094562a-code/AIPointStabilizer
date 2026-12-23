"""Local region tracking in proxy coordinates. Independent of point tracking."""

import cv2 as cv
import numpy as np

from product import circular


def clipped_rect(center, size, shape):
    lo = np.maximum(0, np.floor(center - size / 2)).astype(int)
    hi = np.minimum(shape[1::-1], np.ceil(center + size / 2)).astype(int)
    return tuple(map(int, (*lo, *np.maximum(0, hi - lo))))


def bounds(mask):
    y, x = np.nonzero(mask)
    if not len(x):
        return None
    edges = []
    for a in (x, y):
        c = np.bincount(a).cumsum()
        edges.append(np.searchsorted(c, [0.018 * len(a), 0.982 * len(a)]))
    lo, hi = np.asarray(edges).T
    return (lo + hi + 1) * 0.5, hi - lo + 1, len(x)


class ColorAnchor:
    """Select a distinctive component, including a cap on a transparent product."""

    def __init__(self, frame, center, size):
        self.size = size
        self.offset = np.zeros(2)
        self.active = False
        hsv = cv.cvtColor(frame, cv.COLOR_BGR2HSV)
        x, y, w, h = clipped_rect(center, size, hsv.shape)
        crop = hsv[y : y + h, x : x + w]
        a, b, m, n = clipped_rect(center, size * 1.4, hsv.shape)
        ring = hsv[b : b + n, a : a + m].copy()
        ring[y - b : y + h - b, x - a : x + w - a] = 0

        def hist(img):
            hue, sat, val = cv.split(img)
            weight = (sat / 255.0) ** 0.65 * ((sat > 44) & (val > 21))
            counts = np.bincount(hue.ravel(), weights=weight.ravel(), minlength=180)
            return sum(np.roll(counts, k) * (8 - abs(k)) for k in range(-7, 8))

        outer = hist(ring)

        def peak(sample):
            return int(np.argmax(hist(sample) / (1 + outer / max(1, w * h * 0.12))))

        self.cap = False
        if h > w * 0.85:
            top = crop[: max(1, round(0.46 * h))]
            hue = peak(top)
            marker = self.mask(top, hue, 74)
            result = self.measure(marker, center - [x, y], True)
            if result is not None:
                pt, wh, count = result
                bottom = self.mask(crop[h // 2 :], hue, 44).sum()
                if (
                    bottom < count * 0.58
                    and wh[0] > 1.48 * wh[1]
                    and wh[0] > 0.33 * w
                    and 0.07 * h < wh[1] < 0.41 * h
                    and count > 0.023 * w * h
                    and pt[1] + wh[1] * 0.45 < 0.45 * h
                ):
                    self.cap = True
        self.hue = hue if self.cap else peak(crop)
        self.threshold = 65 if self.cap or w > 1.3 * h else 38
        first = (
            result
            if self.cap
            else self.measure(
                self.mask(crop, self.hue, self.threshold), center - [x, y], False
            )
        )
        if first is None:
            return
        pt, self.ref, self.mass = first
        if min(self.ref) < 5 or self.mass < max(
            24, (0.02 if self.cap else 0.055) * w * h
        ):
            return
        # A color as common outside the box is not a subject landmark.
        surrounding = max(1, n * m - h * w)
        if self.mask(
            ring, self.hue, self.threshold
        ).sum() / surrounding > 0.76 * self.mass / (w * h):
            return
        self.offset = pt + [x, y] - center
        self.ellipse = self.cap or (self.ref[0] > 1.45 * self.ref[1] and w > 1.28 * h)
        self.active = True

    @staticmethod
    def mask(hsv, hue, threshold):
        h, s, v = cv.split(hsv)
        mask = ((circular(h, hue) < 13) & (s >= threshold) & (v >= 21)).astype("uint8")
        if min(mask.shape) >= 32:
            mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
        return cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((3, 3), np.uint8))

    def measure(self, mask, pred, compact):
        count, ids, stats, centers = cv.connectedComponentsWithStats(mask)
        if count <= 1:
            return None
        area = stats[1:, cv.CC_STAT_AREA]
        dist = np.linalg.norm((centers[1:] - pred) / self.size, axis=1)
        score = area / (1 + 5 * dist)
        idx = score.argmax()
        if compact or self.size[0] > 1.3 * self.size[1]:
            group = ids == idx + 1
        else:
            # Keep separated faces of a package, without collecting distant clutter.
            use = (area >= max(10, area[idx] * 0.17)) & (dist < 0.64)
            use[idx] = True
            group = np.r_[False, use][ids]
        return bounds(group)

    def find(self, frame, pred, lost):
        if not self.active:
            return None
        expected = pred + self.offset
        span = np.maximum(self.ref * [2.5, 1.8], self.size * 1.6)
        if self.cap:
            span[1] = self.ref[1] * 1.9
        x, y, w, h = clipped_rect(
            expected, span * (1 + min(lost, 10) * 0.06), frame.shape
        )
        if min(w, h) < 6:
            return None
        hsv = cv.cvtColor(frame[y : y + h, x : x + w], cv.COLOR_BGR2HSV)
        result = self.measure(
            self.mask(hsv, self.hue, self.threshold), expected - [x, y], self.cap
        )
        if result is None:
            return None
        point, size, area = result
        ratio = size / self.ref
        mid = point + [x, y] - self.offset
        if not 0.27 < area / self.mass < 4.8 or min(ratio) < 0.47 or max(ratio) > 2.65:
            return None
        if np.linalg.norm((mid - pred) / self.size) > 0.23 + min(0.45, lost * 0.05):
            return None
        if self.ellipse:
            if size[0] < size[1] * 1.1:
                return None
            if self.cap:
                ratio = np.full(2, ratio[0])
        return mid, ratio


class BoxTracker:
    def __init__(self, frame, gray, center, wh, vit):
        self.base = wh
        self.size = wh.copy()
        self.center = center.copy()
        self.velocity = np.zeros(2)
        self.lost = 0
        self.mark = ColorAnchor(frame, center, wh)
        self.vit = vit
        self.scale = np.ones(2)
        self.pattern_size = tuple(
            np.maximum(8, np.rint(wh * 0.76)).astype(int).tolist()
        )
        self.pattern = cv.getRectSubPix(gray, self.pattern_size, tuple(center))
        self.texture = self.pattern.std() > 9
        self.age = 0
        self.background = gray
        # Dark sky and asphalt can dominate the global median during a pan.
        # Test stationary background on textured pixels outside the subject too.
        edge = cv.Canny(gray, 35, 90)
        x, y, w, h = clipped_rect(center, wh * 1.6, gray.shape)
        edge[y : y + h, x : x + w] = 0
        points = np.flatnonzero(edge)
        self.landmarks = points[:: max(1, len(points) // 450)]
        self.initial = center.copy()
        self.foreground_age = 0
        self.still_frames = 0
        self.bright = None
        if max(wh) < 38 and min(wh) >= 10:
            patch = cv.getRectSubPix(
                gray, tuple(np.rint(wh).astype(int)), tuple(center)
            )
            background = cv.getRectSubPix(
                gray, tuple(np.rint(wh * 2).astype(int)), tuple(center)
            )
            if np.percentile(patch, 94) > np.median(background) + 48:
                threshold = max(186, float(np.percentile(patch, 99)) * 0.86)
                yy, xx = np.nonzero(patch > threshold)
                if (
                    len(xx) >= 3
                    and (background > threshold).mean() < 0.5 * len(xx) / patch.size
                ):
                    self.bright = threshold
                    self.glint = (
                        np.array([xx.mean(), yy.mean()])
                        - (np.array(patch.shape[::-1]) - 1) / 2
                    )
        self.last_vit = self.center.copy()
        self.vit_streak = 0

    def moving_object(self, gray, pred):
        # Fixed camera: when a subject leaves its original patch, prefer
        # moving pixels to flowers, netting or other detailed static clutter.
        if np.prod(self.base) > 0.085 * gray.size:
            return None
        drift = cv.absdiff(self.background[::6, ::6], gray[::6, ::6])
        still = np.median(drift) <= 5 and np.mean(drift > 25) < 0.155
        if still and len(self.landmarks) >= 28:
            values = gray.flat[self.landmarks].astype(np.int16)
            still = (
                np.mean(abs(values - self.background.flat[self.landmarks]) > 18) < 0.29
            )
        self.still_frames = self.still_frames + 1 if still else 0
        if self.still_frames < 12 and self.bright is None:
            return None
        wh = self.base
        radius = 4.5 if max(wh) < 40 else 3.2
        x, y, w, h = clipped_rect(pred, wh * radius, gray.shape)
        original = self.background[y : y + h, x : x + w]
        current = gray[y : y + h, x : x + w]
        if self.bright is not None:
            pixels = (current > self.bright).astype(np.uint8)
            n, ids, stats, centers = cv.connectedComponentsWithStats(pixels)
            if n <= 1:
                return None
            gap = np.linalg.norm((centers[1:] + [x, y] - pred) / wh, axis=1)
            areas = stats[1:, 4] / np.prod(wh)
            valid = (
                (areas > 0.012)
                & (areas < 0.72)
                & (gap < 0.85)
                & (stats[1:, 2] < 1.3 * wh[0])
                & (stats[1:, 3] < 1.3 * wh[1])
            )
            if valid.any():
                score = np.minimum(areas, 0.20) / (1 + gap**2 * 8)
                return centers[1 + np.argmax(valid * score)] + [x, y] - self.glint
            return None
        change = (cv.absdiff(current, original) > 28).astype(np.uint8)
        u, v, a, b = clipped_rect(self.initial - [x, y], wh * 1.03, change.shape)
        change[v : v + b, u : u + a] = 0
        k = max(3, int(min(wh) * 0.04) * 2 + 1)
        mask = cv.morphologyEx(change, cv.MORPH_CLOSE, np.ones((k, k), np.uint8))
        n, ids, stats, centers = cv.connectedComponentsWithStats(mask)
        if n <= 1:
            return None
        dist = np.linalg.norm((centers[1:] + [x, y] - pred) / wh, axis=1)
        areas = stats[1:, cv.CC_STAT_AREA] / np.prod(wh)
        weights = np.minimum(areas, 0.65) / (1 + dist**2 * 6)
        valid = (areas > 0.038) & (areas < 1.35) & (dist < 1.55)
        if not valid.any():
            return None
        i = np.argmax(weights * valid) + 1
        pt = centers[i] + [x, y]
        if np.linalg.norm((pt - self.initial) / wh) < 0.82:
            return None
        return pt

    def template(self, g, pred):
        if not self.texture:
            return None
        w, h = self.pattern_size
        radius = (
            (1.15 if max(self.base) < 36 else 0.38) + min(1.0, self.lost * 0.08)
        ) * self.base
        x, y, sw, sh = clipped_rect(pred, [w, h] + 2 * radius, g.shape)
        if sw < w or sh < h:
            return None
        corr = cv.matchTemplate(
            g[y : y + sh, x : x + sw], self.pattern, cv.TM_CCOEFF_NORMED
        )
        _, peak, _, pos = cv.minMaxLoc(corr)
        if peak < (0.62 if max(self.base) < 36 else 0.73):
            return None
        return np.array(pos) + [x, y] + (np.array([w, h]) - 1) * 0.5

    def advance(self, frame, gray, M, score, count):
        self.age += 1
        prev = self.center
        motion = self.velocity * 0.8
        support = count >= 4 and score >= 0.28
        if support:
            motion = M[:2, :2] @ prev + M[:2, 2] - prev
            if np.linalg.norm((motion - self.velocity) / self.size) > 0.35:
                support = False
                motion = self.velocity * 0.8
        pred = prev + motion
        color = self.mark.find(frame, pred, self.lost)
        # Never accept a transformer jump purely on its confidence score.
        vit = None
        confidence = 0
        if self.vit is not None:
            try:
                ok, r = self.vit.update(frame)
                if ok and min(r[2:]) > 2:
                    wh = np.array(r[2:])
                    ratio = wh / self.base
                    pos = np.array(r[:2]) + wh * 0.5
                    confidence = self.vit.getTrackingScore()
                    speed = np.linalg.norm(pos - self.last_vit) / np.linalg.norm(
                        self.base
                    )
                    self.last_vit = pos
                    consistent = (
                        speed < 0.65
                        and 0.26 < min(ratio)
                        and max(ratio) < 2.8
                        and confidence >= 0.26
                    )
                    self.vit_streak = self.vit_streak + 1 if consistent else 0
                    gap = np.linalg.norm((pos - pred) / self.base)
                    if consistent and (
                        gap < 0.55 or (self.vit_streak >= 3 and gap < 5)
                    ):
                        vit = pos
                else:
                    self.vit_streak = 0
            except (cv.error, AttributeError):
                self.vit = None
        center = pred.copy()
        ratio = None
        if color is not None:
            mid, ratio = color
            center = mid if self.lost or not support else pred + 0.55 * (mid - pred)
            quality = max(score, 0.80)
        else:
            match = (
                self.template(gray, pred)
                if self.lost or not support or self.age % 4 == 0
                else None
            )
            if match is not None:
                center = (
                    match if self.lost or not support else pred + 0.28 * (match - pred)
                )
                quality = 0.89
            elif (
                support
                and not self.lost
                and (not self.mark.active or self.age < 4 or vit is not None)
            ):
                quality = max(0.38, score * 0.88)
                if vit is not None:
                    center += 0.045 * (vit - pred)
            elif vit is not None and not self.lost and not self.mark.active:
                center = pred.copy() + 0.28 * (vit - pred)
                quality = 0.42
            else:
                quality = 0.14
                center = prev + self.velocity * 0.72
        if vit is not None and not (self.mark.active and self.mark.cap):
            jump = np.linalg.norm((vit - center) / self.base)
            if quality < 0.35:
                center = vit
                quality = max(0.38, confidence)
            elif (
                self.vit_streak >= 2
                and jump > 0.12
                and (confidence > 0.36 or not support)
            ):
                center += 0.82 * (vit - center)
            elif color is None and confidence > 0.52 and (not support or score < 0.68):
                center += 0.12 * (vit - center)
        if (
            self.lost >= 2
            and support
            and count >= 7
            and score > 0.65
            and self.mark.active
            and not self.mark.cap
            and vit is not None
        ):
            center = 0.6 * vit + 0.4 * pred
            quality = 0.4
        moving = self.moving_object(gray, prev + self.velocity)
        # Never let a frame difference displace a jointly confirmed landmark.
        if support and color is not None and count >= 6 and score > 0.60:
            moving = None
            self.foreground_age = 0
        if moving is not None and not (self.mark.active and self.mark.cap):
            distance = np.linalg.norm((moving - prev) / self.base)
            gap = np.linalg.norm((center - moving) / self.base)
            if (
                gap > 0.15
                or self.foreground_age
                or quality < 0.35
                or self.bright is not None
            ):
                if distance < 1.6 and (
                    self.foreground_age
                    or self.lost
                    or gap > 0.28
                    or quality < 0.35
                    or self.bright is not None
                ):
                    self.foreground_age += 1
                    center = moving
                    quality = 0.68
                    ratio = None
                    support = False
        elif self.bright is not None and self.foreground_age >= 3 and self.lost < 2:
            center = prev + self.velocity * 0.94
            quality = 0.14
            support = False
        else:
            self.foreground_age = 0
        if quality >= 0.35:
            if self.lost:
                self.velocity[:] = 0
            else:
                self.velocity = 0.6 * (center - prev) + 0.4 * self.velocity
            self.lost = 0
            if ratio is None and support:
                ratio = self.scale * np.clip(np.linalg.norm(M[0, :2]), 0.97, 1.03)
            if ratio is not None:
                self.scale += np.clip(ratio - self.scale, -0.09, 0.09) * (
                    0.28 if color is not None else 1
                )
                self.scale = np.clip(self.scale, 0.5, 2.3)
                self.size = self.base * self.scale
        else:
            self.velocity *= 0.68
            self.lost += 1
        self.center = np.clip(center, [0, 0], np.array(gray.shape[::-1]) - 1)
        return self.center, quality, support

    def rect(self, shape):
        return clipped_rect(self.center, self.size * 0.89, shape)


def smooth_boxes(rows, corrections, fps):
    good = np.flatnonzero(rows[:, 4] >= 0.35)
    if not len(good):
        return
    # Blend slow drift corrections, preserve fast real motion and bridge short gaps.
    offset = np.cumsum(corrections, axis=0)
    offset[0] = 0
    # For well-observed boxes use optical flow at high frequencies. Colour
    # and detector updates have pixel quantisation and should correct drift.
    sigma = max(1.2, min(7.5, (0.105 if len(good) > 0.95 * len(rows) else 0.043) * fps))
    smooth = cv.GaussianBlur(
        offset, (1, 2 * round(3 * sigma) + 1), sigma, borderType=cv.BORDER_REPLICATE
    )
    rows[:, :2] += smooth - offset
    # Pin the reference itself without adding its one-sided boundary
    # error to every subsequent frame of a fast pan.
    decay = (
        np.exp(-np.arange(len(rows))[:, None] / max(1.0, 0.06 * fps))
        if np.linalg.norm(smooth[0]) > 1.25
        else 1.0
    )
    rows[:, :2] -= smooth[0] * decay
    for a, b in zip(good, good[1:]):
        if 1 < b - a <= max(3, fps * 0.4):
            rows[a + 1 : b, :4] = np.linspace(rows[a, :4], rows[b, :4], b - a + 1)[1:-1]
