"""Adaptive chromatic landmark plus independent transformer and optical flow."""

import cv2 as cv
import numpy as np


def circular(hue, value):
    d = abs(hue.astype(np.int16) - int(value))
    return np.minimum(d, 180 - d)


class Landmark:
    def __init__(self, f, rect):
        x, y, w, h = rect
        self.wh = np.float32([w, h])
        self.center = np.float32([x + w / 2, y + h / 2])
        hsv = cv.cvtColor(f, cv.COLOR_BGR2HSV)
        roi = hsv[y : y + h, x : x + w]
        hist = np.bincount(
            roi[:, :, 0].ravel(),
            weights=((roi[:, :, 1] / 255.0) ** 1.3 * (roi[:, :, 2] > 21)).ravel(),
            minlength=180,
        )
        self.hue = int(np.argmax(sum(np.roll(hist, i) for i in range(-6, 7))))
        self.min_sat = 52
        self.offset = np.zeros(2)
        self.area = None
        found = self.locate(hsv, self.center, True)
        if found is not None:
            mid, area = found
            if area > max(50, 0.06 * w * h):
                self.offset = mid - self.center
                self.area = area

    def locate(self, hsv, pred, first=False):
        expected = pred + self.offset
        radius = self.wh * (0.5 if first else 1.05)
        lo = np.maximum(0, (pred - radius).astype(int))
        hi = np.minimum(hsv.shape[1::-1], (pred + radius).astype(int))
        if min(hi - lo) < 5:
            return None
        a = hsv[lo[1] : hi[1], lo[0] : hi[0]]
        mask = (
            (circular(a[:, :, 0], self.hue) < 13)
            & (a[:, :, 1] >= self.min_sat)
            & (a[:, :, 2] > 21)
        ).astype("uint8")
        mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]
        candidates = []
        for c in contours:
            m = cv.moments(c)
            area = m["m00"]
            if area < max(24, 0.015 * np.prod(self.wh)):
                continue
            center = lo + np.array([m["m10"], m["m01"]]) / area
            if np.linalg.norm((center - expected) / self.wh) > 0.72:
                continue
            candidates.append((area, center))
        if not candidates:
            return None
        total = sum(a for a, _ in candidates)
        if self.area and not 0.3 < total / self.area < 3.8:
            return None
        mid = sum(a * c for a, c in candidates) / total
        if not first and np.linalg.norm((mid - expected) / self.wh) > 0.38:
            return None
        return mid, total

    def refine(self, f, pred, tracker, confidence):
        if self.area:
            found = self.locate(cv.cvtColor(f, cv.COLOR_BGR2HSV), pred)
            if found:
                mid, area = found
                self.area = 0.96 * self.area + 0.04 * area
                return pred * 0.45 + (mid - self.offset) * 0.55, max(confidence, 0.8)
        if tracker is not None and np.linalg.norm((tracker - pred) / self.wh) < 0.45:
            return pred * 0.79 + tracker * 0.21, max(confidence, 0.49)
        return pred, confidence * 0.7


def constrain(affine, size, zoom):
    # Saturate pan to the valid crop window rather than mirroring large edge regions.
    half = np.asarray(size) / 2
    m = affine.copy()
    shift = half - m[:, :, :2] @ half
    m[:, :, 2] = shift + np.clip(
        m[:, :, 2] - shift, -half * (zoom - 1), half * (zoom - 1)
    )
    return m
