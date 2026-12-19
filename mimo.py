"""MiMo receives motion statistics, never paths, pixels or audio."""

import json
import urllib.request
import numpy as np
from providers import NoRedirect

BASE = "https://api.xiaomimimo.com/v1"
MODEL = "mimo-v2.6-pro"


def summary(rows, fps):
    a = np.diff(rows[:, :2], axis=0)
    stats = []
    step = round(fps * 0.5)
    for i in range(0, len(a), step):
        b = a[i : i + step]
        stats.append(
            [
                round(i / fps, 2),
                *np.round(b.sum(0), 1).tolist(),
                round(float(np.linalg.norm(b - b.mean(0), axis=1).mean()), 2),
                round(float(rows[i : i + step, 4].mean()), 2),
            ]
        )
    return {"seconds": round(len(rows) / fps, 3), "fps": round(fps, 3), "motion": stats}


def recommend(rows, fps, key, goal="", model=MODEL):
    prompt = (
        """你是剪辑师。分析本地跟踪统计，每行依次是起始秒、半秒内水平/垂直位移、抖动指标、跟踪质量。未提供画面和声音，不猜画面内容。给一个有节奏的60fps剪辑方案，保留原时长的70%以上，以动作变化为依据安排一次明显慢放，其他段回到常速或略加速。仅返回 JSON，start 和 end 为原片入出点秒数，speeds 是在入出点之间按源时间等距分布的5个速度倍率(0.5至2)，reason 用80字内中文说明依据。示例 {"start":0,"end":4,"speeds":[1,1.2,0.5,1,1],"reason":"..."}。用户要求："""
        + goal
        + "\n"
        + json.dumps(summary(rows, fps))
    )
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_completion_tokens": 1600,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        BASE + "/chat/completions",
        json.dumps(payload).encode(),
        {"api-key": key.strip(), "Content-Type": "application/json"},
    )
    with urllib.request.build_opener(NoRedirect).open(req, timeout=75) as r:
        data = json.load(r)
    txt = data["choices"][0]["message"]["content"]
    d = json.loads(txt[txt.index("{") : txt.rindex("}") + 1])
    dur = len(rows) / fps
    start, end = max(0, float(d["start"])), min(dur, float(d["end"]))
    speeds = np.asarray(d["speeds"], float)
    if not (
        0 <= start < end <= dur and speeds.shape == (5,) and np.isfinite(speeds).all()
    ):
        raise ValueError("建议超出范围，请重新生成")
    return dict(
        start=start,
        end=end,
        speeds=speeds.clip(0.5, 2).tolist(),
        reason=str(d["reason"])[:220],
        model=data.get("model", model),
        usage=data.get("usage", {}),
    )
