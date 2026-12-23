"""Timeline playback worker. Tk only reads completed pictures and playback clocks."""

from collections import deque
import queue, subprocess, tempfile, threading, time, wave
from pathlib import Path
import numpy as np
import cv2 as cv
import engine, retime, rhythm

try:
    import winsound
except ImportError:
    winsound = None


def mute():
    if winsound:
        try:
            winsound.PlaySound(None, 0)
        except RuntimeError:
            pass


def start_sound(path):
    if path and winsound:
        try:
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
            return True
        except RuntimeError:
            pass
    return False


def audio_proxy(path, seconds, folder):
    if path == rhythm.DEMO:
        # This worker may outlive the preview folder on quick project switches.
        return np.concatenate([b[::3].mean(1) for b in rhythm.blocks(60 * 8)])
    if not path:
        return np.empty(0)
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        path,
        "-vn",
        "-t",
        str(min(600, seconds)),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "f32le",
        "pipe:1",
    ]
    try:
        data = subprocess.check_output(
            cmd, creationflags=retime.FLAGS, stderr=subprocess.DEVNULL, timeout=45
        )
        return np.frombuffer(data, dtype="<f4")
    except (OSError, subprocess.SubprocessError):
        return np.empty(0)


def wave_peaks(samples):
    n = len(samples) // 160
    if not n:
        return np.empty(0)
    a = np.max(np.abs(samples[: n * 160].reshape(-1, 160)), 1)
    return np.clip(np.sqrt(a / max(0.001, float(np.percentile(a, 99)))), 0, 1)


def pcm_window(samples, music, dst, src, offset, seconds, rate=16000):
    t = offset + np.arange(int(seconds * rate)) / rate
    pos = np.rint((t if music else np.interp(t, dst, src)) * rate).astype(np.int64)
    if not music:
        first = int(np.ceil(src[0] * rate - 1e-7))
        last = int(np.ceil(src[-1] * rate - 1e-7)) - 1
        if last < first:
            return np.zeros(len(pos), dtype="<i2")
        np.clip(pos, first, last, out=pos)
    elif music == rhythm.DEMO:
        pos %= len(samples)
    y = samples[np.minimum(pos, len(samples) - 1)].copy()
    y[pos >= len(samples)] = 0
    return (np.clip(y, -1, 1) * 32767).astype("<i2")


class Preview:
    def __init__(self, path, n, fps, width, height):
        self.path = path
        self.n = n
        self.fps = fps
        k = min(1, 512 / max(width, height))
        self.w, self.h = [max(2, round(v * k / 2) * 2) for v in (width, height)]
        self.frames = []
        self.samples = {}
        self.peaks = {}
        self.beats = {}
        self.errors = queue.SimpleQueue()
        self.temp = tempfile.TemporaryDirectory(prefix="aps-preview-")
        self.folder = Path(self.temp.name)
        self.halt = threading.Event()
        self.jobs = queue.Queue()
        self.soundjobs = queue.Queue()
        self.generation = 0
        self.pending = deque()
        self.primed = False
        self.generated = 0
        self.ready = False
        self.t0 = None
        self.offset = 0
        self.total = 0
        self.metrics = []
        self.method = ""
        self.request_audio(path)
        for f in (self.proxy, self.audio_worker):
            threading.Thread(target=f, daemon=True).start()
        self.worker = threading.Thread(target=self.run, daemon=False)
        self.worker.start()

    def request_audio(self, key):
        if key and key not in self.samples:
            self.soundjobs.put(key)

    def audio_worker(self):
        while not self.halt.is_set():
            key = self.soundjobs.get()
            if key is None:
                break
            if key in self.samples:
                continue
            try:
                samples = audio_proxy(key, self.n / self.fps * 2 + 2, self.folder)
                self.peaks[key] = wave_peaks(samples)
                if key != self.path:
                    try:
                        self.beats[key] = rhythm.detect(key, self.n / self.fps * 2 + 2)
                    except Exception:
                        self.beats[key] = np.empty(0)
                self.samples[key] = samples
            except Exception:
                self.samples[key] = np.empty(0)

    def proxy(self):
        # JPEG index, bounded RAM. For longer clips fall through to a seekable decoder.
        cap = cv.VideoCapture(self.path)
        try:
            used = 0
            for _ in range(self.n):
                if self.halt.is_set() or used > 80 * 1024 * 1024:
                    break
                ok, f = cap.read()
                if not ok:
                    break
                f = cv.resize(f, (self.w, self.h), interpolation=cv.INTER_LINEAR)
                jpeg = cv.imencode(".jpg", f, [cv.IMWRITE_JPEG_QUALITY, 89])[1]
                self.frames.append(jpeg)
                used += jpeg.nbytes
        finally:
            self.ready = True
            cap.release()

    def stop(self):
        self.generation += 1
        self.pending = deque()
        self.primed = False
        self.generated = 0
        self.t0 = None
        mute()

    def close(self):
        self.stop()
        self.halt.set()
        self.jobs.put(None)
        self.soundjobs.put(None)

    def submit(self, dst, src, at, method, ms, size, music, sound, playing=True):
        self.stop()
        self.offset = float(np.clip(at, 0, dst[-1]))
        self.total = float(dst[-1])
        self.metrics = []
        self.jobs.put(
            (
                self.generation,
                dst,
                src,
                self.offset,
                method,
                ms,
                size,
                music,
                sound,
                playing,
            )
        )

    def take_due(self):
        """Drain a bounded queue against the audio clock. Never wait in Tk."""
        items = self.pending
        if not self.primed or not items:
            return None
        frame = int(
            (self.offset + (time.perf_counter() - self.t0 if self.t0 else 0)) * 60
            + 0.0001
        )
        if self.t0 is not None and items[0][1] > frame:
            return None
        latest = items.popleft()
        while items and items[0][1] <= frame - 1:
            latest = items.popleft()
        return latest

    def run(self):
        neural_flow = None
        cap = None
        reader_index = -1
        optical = retime.Optical(self.w, self.h)

        def read(i):
            nonlocal cap, reader_index
            if i < len(self.frames):
                return cv.imdecode(self.frames[i], cv.IMREAD_COLOR)
            if cap is None:
                cap = cv.VideoCapture(self.path)
            if reader_index + 1 != i:
                cap.set(1, i)
            ok, f = cap.read()
            if not ok:
                raise ValueError("预览解码中断")
            reader_index = i
            return cv.resize(f, (self.w, self.h))

        try:
            while not self.halt.is_set():
                job = self.jobs.get()
                if job is None:
                    break
                seq, dst, src, offset, method, ms, size, music, sound, playing = job
                if seq != self.generation:
                    continue
                pending = self.pending
                try:
                    cache = {}
                    if neural_flow is not None and method != "RIFE":
                        neural_flow.close()
                        neural_flow = None
                    if method == "RIFE" and neural_flow is None:
                        import neural

                        neural_flow = neural.Neural(self.w, self.h, optical, fast=True)
                        neural_flow.size = tuple(
                            max(
                                64,
                                round(v * min(1, 160 / max(self.w, self.h)) / 32) * 32,
                            )
                            for v in (self.w, self.h)
                        )
                        if neural_flow.reason:
                            self.errors.put(neural_flow.reason)
                    opt = neural_flow if method == "RIFE" else optical
                    optical.pair = -1
                    track = music or (self.path if sound else "")
                    af = None
                    if playing and track:
                        self.request_audio(track)
                        for _ in range(120):
                            if track in self.samples or seq != self.generation:
                                break
                            time.sleep(0.01)
                        samples = self.samples.get(track, ())
                        if len(samples):
                            af = self.folder / f"p{seq % 2}.wav"
                            with wave.open(str(af), "wb") as wav:
                                wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                                for second in range(
                                    0, int(np.ceil(dst[-1] - offset)), 10
                                ):
                                    if seq != self.generation:
                                        break
                                    audio = pcm_window(
                                        samples,
                                        music,
                                        dst,
                                        src,
                                        offset + second,
                                        min(10, dst[-1] - offset - second),
                                    )
                                    wav.writeframesraw(audio.tobytes())
                        else:
                            self.errors.put("未能读取音轨，当前静音预览")

                    def get(i):
                        if i not in cache:
                            raw = read(i)
                            after = (
                                engine.warp(raw, ms[min(i, len(ms) - 1)], size)
                                if ms is not None
                                else raw
                            )
                            cache[i] = (raw, after)
                            while len(cache) > 4:
                                del cache[next(iter(cache))]
                        return cache[i]

                    lo, hi = engine.interval(
                        {"start": src[0], "end": src[-1]}, self.n, self.fps
                    )
                    normal = np.allclose(dst, src - src[0])
                    end = max(1, round(dst[-1] * 60))
                    frame = min(end - 1, int(offset * 60 + 0.0001))
                    while seq == self.generation and frame < end:
                        if len(pending) >= 12:
                            time.sleep(0.002)
                            continue
                        if self.t0 is not None and playing:
                            due = int((offset + time.perf_counter() - self.t0) * 60)
                            frame = max(frame, min(end - 1, due))
                        pos = min(
                            hi - 1, max(lo, np.interp(frame / 60, dst, src) * self.fps)
                        )
                        i = int(pos)
                        u = pos - i
                        raw, a = get(i)
                        nearest = i + int(u >= 0.5)
                        mix = retime.should_mix(u, self.fps, method, normal)
                        if mix and i + 1 < hi:
                            raw2, b = get(i + 1)
                            a = opt.mix(a, b, u, i)
                            if nearest != i:
                                raw = raw2
                        elif nearest != i:
                            raw, a = get(i + 1)
                        if seq != self.generation:
                            break
                        self.method = (
                            "光流回退"
                            if method == "RIFE" and neural_flow.reason
                            else (
                                "RIFE 快速 · " + opt.backend
                                if method == "RIFE"
                                else method
                            )
                        )
                        pending.append((seq, frame, nearest, raw, a, af))
                        self.generated += 1
                        frame += 1
                        if not playing or frame >= end or len(pending) >= 8:
                            self.primed = True
                        if not playing:
                            break
                except Exception as err:
                    if seq == self.generation:
                        self.errors.put("预览失败 · " + str(err)[:85])
        finally:
            if cap is not None:
                cap.release()
            if neural_flow:
                neural_flow.close()
            try:
                self.temp.cleanup()
            except OSError:
                pass
