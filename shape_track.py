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


def constrain(L, offset, size, fps, cap, product, edge=False):
    """Minimize constant zoom, then steer away from impending invalid pixels.
    All displacements are in source coordinates. The allowed rectangle changes
    per frame with the estimated scale and rotation.
    """
    half = np.asarray(size, float) / 2
    if np.allclose(L, np.eye(2), atol=1e-10, rtol=0) and np.max(np.abs(offset)) < 1e-7:
        return np.tile(np.eye(3)[:2], (len(L), 1, 1)), 1.0
    cap = max(1.0, float(cap))
    safe = half - np.minimum(1.25, half * (1 - 1 / cap))
    inv = np.linalg.inv(L)
    span = np.abs(inv) @ half
    # If rotation/scale alone cannot fit, continuously attenuate the correction.
    invalid = (span > safe * cap + 1e-8).any(1)
    if np.any(invalid):
        a = L[invalid]
        blend = np.zeros(len(a))
        end = np.ones(len(a))
        eye = np.eye(2)
        for _ in range(16):
            mid = (blend + end) / 2
            trial = eye + mid[:, None, None] * (a - eye)
            fits = (np.abs(np.linalg.inv(trial)) @ half <= safe * cap).all(1)
            blend = np.where(fits, mid, blend)
            end = np.where(fits, end, mid)
        L[invalid] = eye + blend[:, None, None] * (a - eye)
        inv = np.linalg.inv(L)
        span = np.abs(inv) @ half
    requested = np.einsum("nij,nj->ni", inv, offset)
    needed = (span / np.maximum(safe - abs(requested), 0.01)).max(axis=1)
    # Select enough headroom for abrupt excursions but leave deliberate
    # long camera moves intact. The crop is constant for the entire shot.
    limit = cap
    if product:
        # Budget for a one-second local excursion. Long orbits can drift
        # gently instead of imposing a fixed 26% crop on every product.
        r = max(1, round(0.50 * fps))
        kernel = np.ones((2 * r + 1, 1), np.uint8)
        travel = cv.dilate(requested, kernel) - cv.erode(requested, kernel)
        rapid = np.max((travel * 0.5 + span - safe) / half)
        limit = min(cap, 1 / max(0.01, 1 - rapid))
    z = min(
        cap, max(1.0, float((span / safe).max()), min(limit, float(np.max(needed))))
    )
    bounds = np.maximum(0, safe - span / z)
    if edge:
        # Reserve only enough periphery for an orbit. Other profiles remain rigid.
        shortfall = np.maximum(
            0.0, np.max(-bounds - requested, 0) - np.min(bounds - requested, 0)
        )
        bounds += np.minimum(half * 0.08, shortfall * 0.5 + 0.01)
    lower, upper = -bounds - requested, bounds - requested
    if (lower > 0).any() or (upper < 0).any():
        # Binary search the smallest feasible peak velocity of the correction.
        # Each sample places a cone constraint on all earlier/later samples.
        t = np.arange(len(L))[:, None]

        def floor(a, v):
            return np.maximum(
                np.maximum.accumulate(a + t * v, axis=0) - t * v,
                np.maximum.accumulate((a - t * v)[::-1], axis=0)[::-1] + t * v,
            )

        lo = np.zeros(2)
        hi = np.ptp(requested, axis=0) + 1
        for _ in range(14):
            mid = (hi + lo) * 0.5
            fits = (floor(lower, mid) <= upper + 1e-8).all(axis=0)
            lo = np.where(fits, lo, mid)
            hi = np.where(fits, mid, hi)
        v = np.maximum(hi * 1.10, (0.2 if edge else 3.5) / fps)
        l, u = floor(lower, v), -floor(-upper, v)
        preferred = np.zeros_like(l)
        if edge:
            # When opposite edges cannot both be covered by one composition,
            # steer once between the two extremes. Returning to zero in the
            # middle of an orbit creates a visible second swing.
            left, right = lower.max(0), upper.min(0)
            start = lower.argmax(0)
            gap = upper.argmin(0) - start
            mix = np.clip((t - start) / np.where(gap == 0, 1, gap), 0, 1)
            preferred = np.where(
                left > right, left + mix * (right - left), np.clip(0, left, right)
            )
        q = np.clip(preferred, l, u)
        # Smooth the allowed path and project back onto the hard bounds.
        for factor in (0.32, 0.18, 0.08, 0.035):
            q = np.clip(blur(q, max(0.65, fps * factor)), l, u)
        requested = np.clip(requested + q, -bounds, bounds)
    offset = np.einsum("nij,nj->ni", L, requested)
    return np.concatenate(
        [L * z, (half + z * offset - L @ (half * z))[:, :, None]], axis=2
    ), z
