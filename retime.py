"""Source-time curve and streaming 60 Hz renderer."""

import os, shutil, subprocess, tempfile
from pathlib import Path
import engine as e
import formats
from engine import cv, np

FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def effective(cut):
    """Keep disabled edits intact in the project. Preview and export share this view."""
    d = cut.copy()
    if not cut.get("beats_on", True):
        if d.get("music"):
            d.update(music="", sound=cut.get("original_sound", True))
        d["speeds"] = cut.get("pre_beat", d["speeds"])
    if not cut.get("speed_on", True):
        d["speeds"] = [1.0] * 5
    return d


def speed_at(u, speeds):
    p = np.clip(np.asarray(u) * 4, 0, 4)
    i = np.minimum(p.astype(int), 3)
    f = p - i
    v = np.array(speeds, float)
    return v[i] + (v[i + 1] - v[i]) * f * f * (3 - 2 * f)


def clock(start, end, speeds):
    if not (
        0 <= start < end and len(speeds) == 5 and all(0.5 <= x <= 2 for x in speeds)
    ):
        raise ValueError("入点须早于出点，速度限制 0.5–2.0")
    t = np.linspace(start, end, max(101, int((end - start) * 240) + 1))
    inv = 1 / speed_at((t - start) / (end - start), speeds)
    out = np.r_[0, np.cumsum((inv[:-1] + inv[1:]) * 0.5 * np.diff(t))]
    return out, t


def mapping(start, end, speeds):
    dst, src = clock(start, end, speeds)
    n = max(1, round(dst[-1] * 60))
    return np.interp(np.arange(n) / 60, dst, src)


class Optical:
    def __init__(self, w, h):
        self.scale = min(1, 640 / max(w, h))
        self.size = (max(16, round(w * self.scale)), max(16, round(h * self.scale)))
        self.xy = np.stack(
            np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)),
            axis=2,
        )
        self.dis = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
        self.pair = -1

    def mix(self, a, b, t, i):
        h, w = a.shape[:2]
        if i != self.pair:
            x, y = [
                cv.cvtColor(
                    cv.resize(f, self.size, interpolation=cv.INTER_AREA),
                    cv.COLOR_BGR2GRAY,
                )
                for f in (a, b)
            ]
            self.cut = cv.mean(cv.absdiff(x, y))[0] > 40
            if not self.cut:
                self.forward = self.dis.calc(x, y, None)
                self.backward = self.dis.calc(y, x, None)
            self.pair = i
        if self.cut:
            return a if t < 0.5 else b

        def move(frame, flow, v):
            m = self.xy - cv.resize(flow, (w, h)) * float(v / self.scale)
            return cv.remap(
                frame, m, None, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE
            )

        return cv.addWeighted(
            move(a, self.forward, t),
            float(1 - t),
            move(b, self.backward, 1 - t),
            float(t),
            0,
        )


def run(cmd):
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", *cmd],
        capture_output=True,
        creationflags=FLAGS,
    )
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[-500:])


def audio(src, directory, start, end, speeds, n):
    # Map PCM sample positions through exactly the same time curve. Pitch follows speed.
    pcm = directory / "in.raw"
    result = directory / "out.raw"
    run(
        [
            "-i",
            src,
            "-ss",
            str(start),
            "-t",
            str(end - start),
            "-vn",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-f",
            "f32le",
            str(pcm),
        ]
    )
    if not pcm.stat().st_size:
        return None
    x = np.memmap(pcm, dtype="<f4", mode="r").reshape(-1, 2)
    dst, source = clock(start, end, speeds)
    with result.open("wb") as f:
        for j in range(0, n * 800, 48000):
            pos = (
                np.interp(np.arange(j, min(j + 48000, n * 800)) / 48000, dst, source)
                - start
            ) * 48000
            i = np.clip(pos.astype(int), 0, len(x) - 1)
            u = (pos % 1)[:, None]
            y = x[i] * (1 - u) + x[np.minimum(i + 1, len(x) - 1)] * u
            y[pos >= len(x)] = 0
            f.write(y.astype("<f4").tobytes())
    del x
    return result


def should_mix(u, fps, method, normal):
    return method != "采样" and 0.025 < u < 0.975 and not (59.5 < fps < 60.5 and normal)


def render(
    src,
    out,
    ms,
    size,
    start,
    end,
    speeds,
    progress=lambda x: None,
    limit=1920,
    sound=True,
    neural_mode=False,
    music="",
    report=None,
    method=None,
    preset=formats.DEFAULT,
):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("需要 FFmpeg 和 ffprobe")
    ext, video_codec, audio_codec = formats.FORMATS[preset]
    if Path(out).suffix.lower() != ext:
        raise ValueError("文件扩展名应为 " + ext)
    if Path(out).resolve() in {Path(src).resolve(), Path(music or src).resolve()}:
        raise ValueError("请选择不同的导出文件")
    n, fps, W, H = e.probe(src)
    if end > n / fps + 0.001:
        raise ValueError("出点超过片尾")
    method = method or ("RIFE" if neural_mode else "光流")
    neural_mode = method == "RIFE"
    lo, hi = e.interval({"start": start, "end": end}, n, fps)
    # Clamp both neighbors, including the last fractional frame of a slow cut.
    positions = np.clip(mapping(start, end, speeds) * fps, lo, hi - 1)
    normal = all(x == 1 for x in speeds)
    factor = min(1, limit / max(W, H)) if limit else 1
    w, h = [max(2, round(x * factor / 2) * 2) for x in (W, H)]
    cap = cv.VideoCapture(src) if video_codec else None
    count = 0
    neural_flow = None
    try:
        with tempfile.TemporaryDirectory(dir=Path(out).parent) as tmp:
            folder = Path(tmp)
            final = folder / ("final" + ext)
            if video_codec:
                movie = folder / ("stream" + ext)
                cmd = [
                    "ffmpeg",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-f",
                    "rawvideo",
                    "-s",
                    f"{w}x{h}",
                    "-pix_fmt",
                    "bgr24",
                    "-r",
                    "60",
                    "-i",
                    "pipe:0",
                    "-an",
                    "-c:v",
                    *video_codec.split(),
                    str(movie),
                ]
                flow = Optical(w, h)
                if neural_mode:
                    import neural

                    flow = neural_flow = neural.Neural(w, h, flow)

                def read(i):
                    ok, f = cap.read()
                    if not ok:
                        raise ValueError("视频解码中断")
                    if (W, H) != (w, h):
                        f = cv.resize(f, (w, h), interpolation=cv.INTER_AREA)
                    return e.warp(f, ms[min(i, len(ms) - 1)], size)

                idx = lo
                cap.set(1, idx)
                a = read(idx)
                b = read(idx + 1) if idx + 1 < hi else a
                with tempfile.TemporaryFile() as log:
                    p = subprocess.Popen(
                        cmd, stdin=subprocess.PIPE, stderr=log, creationflags=FLAGS
                    )
                    try:
                        for j, at in enumerate(positions):
                            while idx < int(at):
                                idx += 1
                                a = b
                                b = read(idx + 1) if idx + 1 < hi else a
                            u = at - idx
                            if should_mix(u, fps, method, normal):
                                f = flow.mix(a, b, u, idx)
                                count += 1
                            else:
                                f = a if u < 0.5 else b
                            p.stdin.write(f.tobytes())
                            progress(0.96 * (j + 1) / len(positions))
                        p.stdin.close()
                        if p.wait():
                            raise BrokenPipeError()
                    except BrokenPipeError:
                        log.seek(0)
                        raise RuntimeError(log.read().decode(errors="replace")[-500:])
                    finally:
                        if p.poll() is None:
                            p.kill()
                            p.wait()
                        if not p.stdin.closed:
                            p.stdin.close()
                if neural_flow:
                    neural_flow.close()
                    if report is not None:
                        report.update(
                            backend=neural_flow.backend,
                            neural=neural_flow.count,
                            reason=neural_flow.reason,
                        )
            has_audio = (
                sound
                and not music
                and subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-select_streams",
                        "a:0",
                        "-show_entries",
                        "stream=index",
                        "-of",
                        "csv=p=0",
                        src,
                    ],
                    creationflags=FLAGS,
                ).strip()
            )
            snd = (
                audio(src, folder, start, end, speeds, len(positions))
                if has_audio
                else None
            )
            if music:
                import rhythm

                snd = folder / "beat.raw"
                if music == rhythm.DEMO:
                    rhythm.compose(snd, len(positions))
                else:
                    run(
                        [
                            "-i",
                            music,
                            "-vn",
                            "-af",
                            "apad",
                            "-t",
                            str(len(positions) / 60),
                            "-ar",
                            "48000",
                            "-ac",
                            "2",
                            "-f",
                            "f32le",
                            str(snd),
                        ]
                    )
            if report is not None:
                report.update(width=w, height=h, has_audio=bool(snd))
            if snd:
                progress(0.97)
                run(
                    [
                        *(["-i", str(movie)] if video_codec else []),
                        "-f",
                        "f32le",
                        "-ar",
                        "48000",
                        "-ac",
                        "2",
                        "-i",
                        str(snd),
                        *(["-c:v", "copy"] if video_codec else []),
                        "-c:a",
                        *audio_codec.split(),
                        *(
                            ["-movflags", "+faststart"]
                            if ext in (".mp4", ".mov", ".m4a")
                            else []
                        ),
                        str(final),
                    ]
                )
            elif not video_codec:
                raise ValueError("未启用音轨或原片无音频，请先选择配乐或打开原声")
            progress(1)
            os.replace(final if snd else movie, out)
    finally:
        if neural_flow:
            neural_flow.close()
        if cap is not None:
            cap.release()
    return len(positions), count
