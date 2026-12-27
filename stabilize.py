"""Offline camera paths. Work only on retained samples, with no network or model."""

import cv2 as cv
import numpy as np


def trend(values, sigma):
    """Gaussian-weighted local linear fit, including truncated end windows.

    A pan or a steady push stays linear even in the first and last frames.
    The two convolutions avoid an n-by-window trajectory allocation.
    """
    a = np.asarray(values, dtype=float)
    if len(a) < 3 or sigma < 0.5:
        return a.copy()
    radius = min(len(a) - 1, max(2, round(3 * sigma)))
    t = np.arange(-radius, radius + 1, dtype=float)
    kernel = np.exp(-0.5 * (t / sigma) ** 2)
    data = np.column_stack((np.ones(len(a)), a))

    def conv(x, k):
        return cv.filter2D(x, -1, k[:, None], borderType=cv.BORDER_CONSTANT)

    s0 = conv(data, kernel)
    s1 = conv(data, kernel * t)
    s2 = conv(data[:, :1], kernel * t * t)
    denom = s0[:, :1] * s2 - s1[:, :1] ** 2
    return ((s0[:, 1:] * s2 - s1[:, 1:] * s1[:, :1]) / denom).reshape(a.shape)


def shock_weight(xy, size, fps):
    """Keep the slow pan but fully correct abrupt lateral kicks around it."""
    if len(xy) < 3:
        return np.zeros(len(xy))
    # There is no velocity sample before the in point. Inserting a zero
    # there makes a fast but linear pan look like an impact.
    delta = np.diff(xy, axis=0) / size
    speed = np.linalg.norm(delta - trend(delta, max(1, fps * 0.105)), axis=1)
    peak = np.clip((np.r_[speed[0], speed] * fps - 0.23) / 0.46, 0, 1)
    r = max(1, round(0.18 * fps))
    peak = cv.dilate(peak[:, None], np.ones((2 * r + 1, 1), np.uint8))
    return cv.GaussianBlur(
        peak, (1, 2 * r + 1), max(1, 0.055 * fps), borderType=cv.BORDER_REPLICATE
    ).ravel()


def recommend(rows, size, fps, product=False):
    """Return a preset and the reason, without overriding an editor's settings."""
    good = np.flatnonzero(rows[:, 4] >= 0.35)
    if len(good) < max(4, 0.72 * len(rows)):
        return None, "跟踪不足，先重选清晰的主体或缩短区间"
    if np.diff(np.r_[-1, good, len(rows)]).max() - 1 > max(4, round(0.45 * fps)):
        return None, "主体连续丢失，请在遮挡前后补关键帧或缩短区间"
    x = rows[:, :4].astype(float, copy=True)
    x[:, 2] = np.unwrap(x[:, 2])
    for j in range(4):
        x[:, j] = np.interp(np.arange(len(x)), good, x[good, j])
    if np.max(shock_weight(x[:, :2], size, fps)) > 0.6:
        return "急抖修复", "短时横跳或上下突跳，保留缓慢运镜"
    if product:
        if rows.shape[1] == 7 and np.max(abs(rows[good, 5] - rows[good, 6])) < 0.002:
            return "商品环绕", "尺寸变化一致，锁定商品并保留环绕与缓慢推进"
        return "盒装防抖", "保留包装透视变化，抑制快速旋转和推拉"
    residual = x - trend(x, max(1, fps * 0.18))
    residual[:, :2] /= size
    dx, dy, roll, z = np.percentile(abs(residual), 92, axis=0)
    if z > max(0.008, 1.5 * max(dx, dy), roll):
        return "推拉防抖", "主体大小反复变化，抑制 Z 轴呼吸"
    if roll > 0.009 and roll > max(dx, dy):
        return "步行强稳", "角度晃动，补偿旋转和位移"
    if dy > max(0.002, dx * 1.25):
        return "云台步行", "上下起伏为主，保留横移"
    if np.ptp(x[:, 0]) / size[0] > 0.18 and dx < 0.012:
        return "横移跟拍", "持续横移，优先保留跟拍方向"
    if max(dx, dy) > 0.008:
        return "步行强稳", "多方向晃动，增强平移与旋转补偿"
    return "手持轻稳", "小幅抖动，减少不必要的裁切"
