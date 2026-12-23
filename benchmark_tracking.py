"""Measure a local test sequence against frame-aligned rectangle/polygon labels."""

import argparse
import json
from pathlib import Path
import time

import numpy as np

import engine


def score(video, labels, limit=105, width=800):
    boxes = np.loadtxt(labels, delimiter=",", ndmin=2)
    if boxes.shape[1] == 8:
        points = boxes.reshape(-1, 4, 2)
        boxes = np.c_[points.min(1), np.ptp(points, axis=1)]
    if boxes.shape[1] != 4:
        raise ValueError("标签每行应包含 x,y,w,h 或四个角点的坐标")
    n, _, w, h = engine.probe(str(video))
    stop = min(n, len(boxes), limit)
    if stop < 2 or not np.isfinite(boxes[:stop]).all() or (boxes[:stop, 2:] <= 0).any():
        raise ValueError("请提供从第 1 帧起连续有效的人工标注")
    boxes = boxes[:stop]
    roi = boxes[0] / [w, h, w, h]
    if (roi < 0).any() or np.max(roi[:2] + roi[2:]) > 1.001:
        raise ValueError("首帧标注超出画面")
    start = time.perf_counter()
    rows, size = engine.track(
        str(video), [], roi.tolist(), anchor=0, span=(0, stop), width=width
    )
    elapsed = time.perf_counter() - start
    centers = boxes[:, :2] + boxes[:, 2:] / 2
    error = np.linalg.norm(rows[:stop, :2] * [w, h] / size - centers, axis=1)
    diagonal = np.linalg.norm(boxes[:, 2:], axis=1)
    return dict(
        frames=stop,
        median_px=round(float(np.median(error)), 3),
        off_target_percent=round(100 * float(np.mean(error > 0.25 * diagonal)), 3),
        low_confidence_percent=round(100 * float(np.mean(rows[:stop, 4] < 0.35)), 3),
        ms_per_frame=round(1000 * elapsed / stop, 3),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--frames", type=int, default=105)
    parser.add_argument("--width", type=int, choices=(480, 800, 1280), default=800)
    args = parser.parse_args()
    print(json.dumps(score(args.video, args.labels, args.frames, args.width)))
