"""MiMo receives motion statistics, never paths, pixels or audio."""

import json
import numpy as np
from providers import complete

BASE = "https://api.xiaomimimo.com/v1"
MODEL = "mimo-v2.6-pro"


def segment(n, fps, bounds=None):
    """Half-open sample range and clip-local clock, including fractional trims."""
    if n < 1 or not np.isfinite(fps) or fps <= 0:
        raise ValueError("视频没有有效帧")
    start, end = bounds if bounds is not None else (0, n / fps)
    if not 0 <= start < end <= n / fps + 0.001:
        raise ValueError("请检查片段范围")
    lo, hi = (
        min(n, int(np.ceil(start * fps - 1e-8))),
        min(n, int(np.ceil(end * fps - 1e-8))),
    )
    if hi - lo < 2:
        raise ValueError("AI 分析范围至少需要两帧")
    return lo, hi, lo / fps, min(hi / fps, end) - lo / fps


def describe(rows, size, fps):
    """Only aggregate motion. Do not send coordinates or project information."""
    from stabilize import trend

    valid = np.flatnonzero(rows[:, 4] >= 0.35)
    if len(valid) < max(4, 0.72 * len(rows)) or np.diff(
        np.r_[-1, valid, len(rows)]
    ).max() - 1 > max(4, round(0.45 * fps)):
        raise ValueError("跟踪质量不足，请补关键帧或重新框选")
    a = rows[valid, :4].astype(float, copy=True)
    a[:, 2] = np.unwrap(a[:, 2])
    x = np.column_stack([np.interp(np.arange(len(rows)), valid, col) for col in a.T])
    x[:, :2] /= size
    slow = trend(x, max(1, fps * 0.2))
    dx, dy, roll, depth = np.percentile(abs(x - slow), 92, axis=0)
    peak = np.max(np.linalg.norm(np.diff((x - slow)[:, :2], axis=0), axis=1)) * fps
    return dict(
        seconds=round(len(x) / fps, 3),
        fps=round(fps, 2),
        tracked_pct=round(100 * len(valid) / len(x), 2),
        pan_pct=round(float(100 * np.ptp(slow[:, 0])), 2),
        jitter_x_pct=round(float(100 * dx), 3),
        jitter_y_pct=round(float(100 * dy), 3),
        roll_deg=round(float(np.rad2deg(roll)), 3),
        rapid_zoom_pct=round(float(100 * depth), 3),
        slow_zoom_pct=round(float(100 * (slow[-1, 3] - slow[0, 3])), 2),
        peak_translation_pct_per_s=round(float(100 * peak), 1),
    )


def summary(rows, fps):
    a = np.diff(rows[:, :2], axis=0)
    stats = []
    step = max(1, round(fps * 0.5), int(np.ceil(len(a) / 96)))
    for i in range(0, len(a), step):
        b = a[i : i + step]
        stats.append(
            [
                round(i / fps, 2),
                *np.round(b.sum(0), 1).tolist(),
                round(float(np.linalg.norm(b - b.mean(0), axis=1).mean()), 2),
                round(float(rows[i : i + step, 4].mean()), 2),
                round(
                    float(
                        np.rad2deg(
                            np.unwrap(rows[i : i + len(b) + 1, 2])[-1] - rows[i, 2]
                        )
                    ),
                    2,
                ),
                round(float((rows[i + len(b), 3] - rows[i, 3]) * 100), 2),
            ]
        )
    return {"seconds": round(len(rows) / fps, 3), "fps": round(fps, 3), "motion": stats}


def recommend(
    rows, fps, key, goal="", model=MODEL, service="小米 MiMo", url=BASE, *, bounds=None
):
    lo, hi, origin, dur = segment(len(rows), fps, bounds)
    stats = summary(rows[lo:hi], fps)
    stats["seconds"] = round(dur, 3)
    prompt = (
        """你是剪辑师。分析本地跟踪统计，每行依次是片段内起始秒、区间水平/垂直位移、抖动指标、跟踪质量、转角变化度数、对数缩放变化百分数。时间从当前片段0秒开始。未提供画面和声音，不猜画面内容。给一个有节奏的60fps剪辑方案，保留原时长的70%以上，以动作变化为依据安排一次明显慢放，其他段回到常速或略加速。仅返回 JSON，start 和 end 为原片入出点秒数，speeds 是在入出点之间按源时间等距分布的5个速度倍率(0.5至2)，reason 用80字内中文说明依据。示例 {"start":0,"end":4,"speeds":[1,1.2,0.5,1,1],"reason":"..."}。用户要求："""
        + goal
        + "\n"
        + json.dumps(stats, allow_nan=False)
    )
    data, txt = complete(service, url, model, key, prompt, 1600, json_result=True)
    d = json.loads(txt[txt.index("{") : txt.rindex("}") + 1])
    start, end = float(d["start"]), float(d["end"])
    speeds = np.asarray(d["speeds"], float)
    if not (
        0 <= start < min(end, dur)
        and end <= dur + 0.05
        and speeds.shape == (5,)
        and np.isfinite(speeds).all()
    ):
        raise ValueError("建议超出范围，请重新生成")
    return dict(
        start=origin + start,
        end=origin + min(end, dur),
        speeds=speeds.clip(0.5, 2).tolist(),
        reason=str(d["reason"])[:220],
        model=data.get("model", model),
        usage=data.get("usage", {}),
    )
