"""Musical time on the output clock, independent of the source time warp."""

import subprocess
import numpy as np

DEMO = "内置律动 120 BPM"


def detect(path, seconds):
    if path == DEMO:
        return np.arange(0, seconds + 0.01, 0.5)
    # Use spectral flux on a mono proxy. Limit analysis memory for long soundtracks.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            path,
            "-t",
            str(min(180, seconds + 1)),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "11025",
            "-f",
            "f32le",
            "pipe:1",
        ],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    x = np.frombuffer(raw, "<f4")
    if len(x) < 2048:
        raise ValueError("配乐太短")
    win = np.hanning(512)
    frames = np.lib.stride_tricks.sliding_window_view(x, 512)[::110]
    groups = []
    for b in range(0, len(frames), 256):
        groups.append(
            np.log1p(12 * abs(np.fft.rfft(frames[b : b + 256] * win))[:, :150])
        )
    spec = np.vstack(groups)
    energy = np.maximum(0, np.diff(spec, axis=0)).sum(1)
    candidates = np.flatnonzero(energy > np.median(energy) + 0.55 * np.std(energy))
    selected = []
    used = np.zeros(len(energy), bool)
    for i in candidates[np.argsort(-energy[candidates])]:
        if used[i]:
            continue
        selected.append((i * 110 + 256) / 11025)
        used[max(0, i - 24) : i + 25] = True
    if len(selected) < 2:
        raise ValueError("没有足够清晰的鼓点，可改用内置配乐")
    return np.sort(selected)


def align(start, end, hero, speeds, beats):
    from retime import clock

    if not start < hero < end:
        raise ValueError("高光时刻须位于入点与出点之间")

    def timing(v):
        out, src = clock(start, end, v)
        return np.array([np.interp(hero, src, out), out[-1]])

    v = np.array(speeds, float)
    t0 = timing(v)

    def nearest(t):
        return float(beats[np.argmin(abs(beats - t))])

    goal = np.array(list(map(nearest, t0)))
    # Two smooth, overlapping basis functions, solved with a small damped least squares step.
    basis = np.array([[1, 0.9, 0.25, 0, 0], [0, 0, 0.25, 0.9, 1]]).T
    for _ in range(9):
        t = timing(v)
        delta = goal - t
        if np.max(abs(delta)) < 0.003:
            break
        jac = np.stack(
            [
                (
                    timing(np.clip(v + 0.005 * k, 0.5, 2))
                    - timing(np.clip(v - 0.005 * k, 0.5, 2))
                )
                / 0.01
                for k in basis.T
            ],
            axis=1,
        )
        move = np.linalg.lstsq(jac, delta, rcond=0.01)[0]
        v = np.clip(v + basis @ np.clip(move, -0.13, 0.13), 0.5, 2)
    return np.round(v, 5).tolist(), timing(v), goal


def compose(path, frames):
    # Original stereo backing track. Synthesize in blocks to avoid buffering long clips.
    rate = 48000
    rng = np.random.default_rng(38)
    with open(path, "wb") as f:
        for k in range(0, frames * 800, rate):
            t = np.arange(k, min(frames * 800, k + rate)) / rate
            n = (t * 2).astype(int)
            b = t % 0.5
            freq = np.array([55, 65.4064, 73.416, 48.999])[n // 4 % 4]
            kick = (
                0.55
                * np.sin(2 * np.pi * (53 * b + 2.1 * (1 - np.exp(-b * 43))))
                * np.exp(-16 * b)
            )
            noise = rng.standard_normal(len(t))
            noise = np.diff(noise, prepend=0)
            hat = 0.047 * noise * np.exp(-68 * (t % 0.25)) * (0.55 + (t % 0.5 >= 0.25))
            clap = 0.085 * noise * np.exp(-29 * b) * (n % 2 == 1)
            bass = (
                0.18
                * np.sin(2 * np.pi * freq * b)
                * np.exp(-6 * b)
                * np.minimum(1, 50 * b)
            )
            bell = np.zeros_like(t)
            for ratio in [4, 6, 9, 12]:
                bell += (
                    0.042
                    * np.sin(2 * np.pi * freq * ratio * b)
                    * np.exp(-8 * b)
                    * np.minimum(1, 200 * b)
                )
            mix = (
                (kick + hat + clap + bass + bell)
                * np.minimum(1, (0.5 - b) * 75)
                * np.minimum(1, 12 * (frames / 60 - t))
            )
            f.write(
                np.stack([mix, mix - 0.38 * bell], axis=1)
                .clip(-0.98, 0.98)
                .astype("<f4")
                .tobytes()
            )
