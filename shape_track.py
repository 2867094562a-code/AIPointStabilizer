"""Additional shape measurements, in proxy pixels. No object-specific constants."""

import cv2 as cv
import numpy as np
from product import circular


class Region:
    def __init__(self, frame, rect):
        x, y, w, h = rect
        self.wh = np.array([w, h])
        region = cv.cvtColor(frame[y : y + h, x : x + w], cv.COLOR_BGR2HSV)
        hist = np.bincount(
            region[:, :, 0].ravel(),
            weights=((region[:, :, 1] > 40) & (region[:, :, 2] > 21)).ravel(),
            minlength=180,
        )
        mass = sum(np.roll(hist, k) for k in range(-9, 10))
        self.hue = int(np.argmax(mass))
        self.area = mass.max() > 0.12 * w * h
        self.min_sat = 40 if w < h else 64


def outline(frame, anchor, landmark):
    if not landmark.area:
        return None
    h, s, v = cv.split(cv.cvtColor(frame, cv.COLOR_BGR2HSV))
    mask = (
        (circular(h, landmark.hue) < 13) & (s >= landmark.min_sat) & (v > 21)
    ).astype("uint8")
    mask = cv.morphologyEx(mask, cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    groups = []
    wh = landmark.wh
    for c in cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)[0]:
        area = cv.contourArea(c)
        if area < np.prod(wh) * 0.055:
            continue
        mid = np.mean(cv.boxPoints(cv.minAreaRect(c)), axis=0)
        if np.linalg.norm((mid - anchor) / wh) > 0.72:
            continue
        groups.append((area, c))
    if not groups:
        return None
    groups.sort(key=lambda item: -item[0])
    points = np.vstack([c for a, c in groups if a > 0.21 * groups[0][0]])
    hull = cv.convexHull(points)
    if len(hull) < 5:
        return None
    if wh[0] > 1.25 * wh[1]:
        (x, y), (b, w), ang = cv.fitEllipse(hull)
        if not (0.42 * wh[0] < w < 1.6 * wh[0] and 0.25 * wh[1] < b < 1.6 * wh[1]):
            return None
        return x, y, np.log(w), np.deg2rad(ang - 90)
    _, _, w, height = cv.boundingRect(hull)
    if not (0.52 * wh[1] < height < 1.65 * wh[1] and 0.32 * wh[0] < w < 2.2 * wh[0]):
        return None
    m = cv.moments(hull)
    # Estimate the projected upright edges, ignoring top and bottom faces.
    poly = cv.approxPolyDP(hull, 0.015 * cv.arcLength(hull, True), True)[:, 0, :]
    edges = poly - np.roll(poly, 1, axis=0)
    upright = edges[
        (abs(edges[:, 1]) > height * 0.42) & (abs(edges[:, 0]) < abs(edges[:, 1]) * 0.7)
    ]
    if len(upright) < 1:
        return None
    angle = np.median(-np.arctan(upright[:, 0] / upright[:, 1]))
    extent = np.median(np.linalg.norm(upright, axis=1))
    return m["m10"] / m["m00"], m["m01"] / m["m00"], np.log(extent), angle


def blur(a, sigma):
    a = np.ascontiguousarray(a, dtype=float)
    return cv.GaussianBlur(
        a, (1, 2 * int(3 * sigma) + 1), sigma, borderType=cv.BORDER_REPLICATE
    ).reshape(a.shape)


def fuse(rows, measurements, fps):
    # Blend the low-frequency contour estimate with fast interframe motion.
    shape = np.array([m if m is not None else (np.nan,) * 4 for m in measurements])
    good = np.flatnonzero(np.isfinite(shape).all(1))
    if len(good) < max(8, 0.75 * len(rows)):
        return rows
    for j in range(4):
        shape[:, j] = np.interp(np.arange(len(shape)), good, shape[good, j])
    shape = shape[:, [0, 1, 3, 2]]
    radius = max(2, round(0.065 * fps))
    padded = np.pad(shape, ((radius, radius), (0, 0)), mode="edge")
    filtered = np.median(
        np.lib.stride_tricks.sliding_window_view(padded, 2 * radius + 1, axis=0), axis=2
    )
    filtered[:, 2:] -= filtered[0, 2:]
    for j, delay in enumerate((0.04, 0.04, 0.105, 0.235)):
        err = filtered[:, j] - rows[:, j]
        if j >= 2 and np.percentile(np.abs(np.diff(err)), 95) > 0.06:
            continue
        rows[:, j] += blur(err, max(1, delay * fps))
    return rows


def soften_pan(affine, size, fps):
    # Compute the uncovered margin in source space; anticipate peaks rather than
    # abruptly clipping position at the frame where the crop limit is reached.
    half = np.asarray(size) / 2
    lin = affine[:, :, :2]
    inv = np.linalg.inv(lin)
    rel = affine[:, :, 2] - half + lin @ half
    origin = np.einsum("nij,nj->ni", inv, rel)
    room = np.maximum(0, half - abs(inv) @ half)
    missing = origin - np.clip(origin, -room, room)
    if np.max(abs(missing)) < 0.01:
        return affine
    radius = max(3, round(0.43 * fps))

    def envelope(d):
        wide = cv.dilate(np.maximum(0, d), np.ones((radius * 2 + 1, 1), np.uint8))
        return blur(wide, radius * 0.58)

    correction = envelope(missing) - envelope(-missing)
    # Prefer a small reflected edge over a large visible jump of the subject.
    correction -= np.clip(correction * 0.87, -half * 0.09, half * 0.09)
    affine[:, :, 2] -= np.einsum("nij,nj->ni", lin, correction)
    return affine
