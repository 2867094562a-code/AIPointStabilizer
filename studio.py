"""Direct manipulation timeline, transport and live audio/video preview."""

import os
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog as fd

import cv2 as cv
import numpy as np

import desktop as ui
import preview
import retime
import rhythm
from desktop import ACC, BLUE, DIM, FG, GRAY, GREEN, PANEL


def photo(bgr):
    return tk.PhotoImage(data=cv.imencode(".ppm", bgr)[1].tobytes(), format="PPM")


def stamp(seconds):
    minutes, hundredths = divmod(round(seconds * 100), 6000)
    return f"{minutes:02}:{hundredths / 100:05.2f}"


class Studio:
    def slider(self, parent, var, low, high, label):
        bar = tk.Canvas(
            parent, height=24, width=70, bg=PANEL, highlightthickness=0, cursor="hand2"
        )
        bar.pack(fill="x", expand=True, padx=3)

        def redraw(*_):
            w = max(12, bar.winfo_width())
            x = 6 + (w - 12) * (var.get() - low) / (high - low)
            bar.delete("all")
            bar.create_line(6, 12, w - 6, 12, fill=ui.LINE, width=4, capstyle="round")
            bar.create_line(6, 12, x, 12, fill=ACC, width=4, capstyle="round")
            ui.surface(bar, x - 6, 6, 12, 12, 6, FG)
            label.config(text=f"{var.get()}%")

        def slide(ev):
            if var is self.v.get("keep") and self.v["lock"].get():
                self.note("开启位置锁定时，运镜保留暂停使用")
                return
            var.set(
                round(
                    low
                    + (high - low)
                    * np.clip((ev.x - 6) / max(1, bar.winfo_width() - 12), 0, 1)
                )
            )
            self.update()

        var.trace_add("write", redraw)
        bar.redraw_slider = redraw
        bar.bind("<Configure>", redraw)
        for k in ("<Button-1>", "<B1-Motion>"):
            bar.bind(k, slide)

        return bar

    def lock_indicator(self, *args):
        locked = self.v["lock"].get()
        self.keep_bar.config(
            state="disabled" if locked else "normal",
            cursor="arrow" if locked else "hand2",
        )
        self.keep_title.config(
            text="已锁定位置" if locked else "运镜保留", fg=ui.DIM if locked else ui.FG
        )

    def timeline_init(self, r):
        self.media = None
        self.live = None
        self.render_at = 0
        self.seq = None
        self.frame_seen = -1
        self.sound_enabled = True
        self.marks = []
        self.handle = None
        self.resume = False
        self.thumbs = {}
        self.preview_calls = 0
        self.hud = True
        self.fullstrip = None
        self.timeline = tk.Canvas(
            r, bg=PANEL, height=202, highlightthickness=0, cursor="crosshair"
        )
        self.timeline.pack(side="bottom", fill="x", pady=(0, 1))
        self.timeline.bind("<Configure>", lambda _: self.drawtime())
        self.timeline.bind("<Button-1>", self.down)
        self.timeline.bind("<B1-Motion>", self.scrub)
        self.timeline.bind("<ButtonRelease-1>", self.up)
        self.timeline.bind("<Button-3>", self.reset_lane)
        ui.timeline_tools(self, r)
        self.sync_lanes()
        r.bind("[", lambda _: self.trim(True))
        r.bind("]", lambda _: self.trim(False))
        self.pump_timer = r.after(15, self.pump)

    def library(self, left):
        self.shelf = tk.Canvas(
            left, bg=PANEL, height=170, highlightthickness=0, cursor="hand2"
        )
        self.shelf.pack(fill="x", pady=3)
        self.shelf.bind("<Button-1>", self.pick)
        self.shelf.bind("<Configure>", lambda _: self.refresh_library())
        self.shelf.bind(
            "<MouseWheel>",
            lambda e: self.shelf.yview_scroll(-1 if e.delta > 0 else 1, "units"),
        )

    def pick(self, ev):
        if not self.paths:
            self.load()
            return
        idx = int(self.shelf.canvasy(ev.y) // 80)
        if 0 <= idx < len(self.paths) and self.paths[idx] != self.path:
            p = self.paths[idx]
            if p in self.clips:
                self.load(p)
            elif p in self.saved:
                self.open_project(self.saved[p])
            else:
                self.load(p)

    def refresh_library(self):
        c = self.shelf
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        self.count.config(text=str(len(self.paths)))
        c.config(scrollregion=(0, 0, w, max(h, len(self.paths) * 80)))
        if not self.paths:
            ui.rounded(c, 0, 0, w, h, 13, ui.GRAY)
            c.create_image(
                w / 2, h / 2 - 13, image=ui.symbol(c, "film", DIM, ui.GRAY, 25)
            )
            c.create_text(
                w / 2, h / 2 + 15, text="添加视频", font=ui.face(), fill=ui.BLUE
            )
            return
        import batch

        for j, p in enumerate(self.paths):
            y = 80 * j
            thumb, wh, dt = self.thumbs[p]
            active = p == self.path

            if p in self.clips and not active:
                d = self.clips[p]
                dt = f"{d['cut']['start']:.1f}–{d['cut']['end']:.1f}s · {batch.status(d)}"
            elif active and self.cut:
                dt = f"{self.cut['start']:.1f}–{self.cut['end']:.1f}s · " + (
                    batch.status(batch.state(self))
                )
            ui.rounded(
                c,
                1,
                y + 1,
                w - 2,
                75,
                11,
                ui.TINT if active else ui.GRAY,
                outline=BLUE if active else "",
            )
            c.create_image(40, y + 39, image=thumb)
            name = Path(p).name
            if len(name) > 15:
                name = name[:8] + "…" + name[-5:]
            for offset, txt, col in [(16, name, FG), (39, wh, DIM), (59, dt, DIM)]:
                c.create_text(
                    82,
                    y + offset,
                    text=txt,
                    fill=col,
                    anchor="w",
                    font=ui.face(13 if offset == 16 else 12, offset == 16),
                )
        if self.paths:
            self.shelf.yview_moveto(self.paths.index(self.path) / len(self.paths))

    def media_init(self):
        if self.media:
            self.media.close()
            self.retiring = [x for x in self.retiring if x.worker.is_alive()] + [
                self.media
            ]
        self.live = None
        self.fullstrip = None
        self.handle = None
        self.nodes = []
        self.curve_lane = None
        self.render_at = 0
        self.media = preview.Preview(self.path, self.n, self.fps, self.W, self.H)
        self.cut = dict(
            start=0,
            end=self.n / self.fps,
            speeds=[1.0] * 5,
            hero=self.n / self.fps / 2,
            music="",
            method="光流",
            neural=False,
            sound=True,
            full=False,
        )
        self.clock_update()
        if self.path not in self.paths:
            self.paths.append(self.path)
        card = np.zeros((64, 68, 3), np.uint8) + 16
        k = min(68 / self.W, 64 / self.H)
        w = max(1, round(self.W * k))
        h = max(1, round(self.H * k))
        card[(64 - h) // 2 : (64 - h) // 2 + h, (68 - w) // 2 : (68 - w) // 2 + w] = (
            cv.resize(self.f, (w, h), interpolation=cv.INTER_AREA)
        )
        self.thumbs[self.path] = (
            photo(card),
            f"{self.W} × {self.H}",
            f"{stamp(self.n / self.fps)}  ·  {self.fps:.0f} fps",
        )
        self.refresh_library()
        self.wave_id = None
        self.last_buffer = -1
        self.was_ready = False

    def toggle_lane(self, key):
        if not self.cut or self.busy:
            self.lane_options[key].set((self.cut or {}).get(key, True))
            return
        self.cut[key] = self.lane_options[key].get()
        self.retime_now()
        self.note("隐藏轨道仅收起界面 · 停用效果会同步到预览和导出，设置仍保留")

    def sync_lanes(self):
        d = self.cut or {}
        for k, v in self.lane_options.items():
            v.set(d.get(k, True))
        flags = (d.get("show_beats", True), d.get("show_speed", True))
        if flags != getattr(self, "shown_lanes", (True, True)):
            for b in self.optional_tools.values():
                b.pack_forget()
            for title, b in self.optional_tools.items():
                if flags[1 if title == "常速" else 0]:
                    b.pack(side="left", padx=6)
        self.shown_lanes = flags
        self.speed_y = 118 if flags[0] else 76
        self.motion_y = self.speed_y + (57 if flags[1] else 0)
        self.timeline.config(height=self.motion_y + 27)

    def clock_update(self):
        if not self.cut:
            return
        d = self.cut
        d.setdefault("method", "RIFE" if d.get("neural") else "光流")
        d.setdefault("hero", (d["start"] + d["end"]) / 2)
        self.sync_lanes()
        d = retime.effective(d)
        self.dst, self.src = retime.clock(d["start"], d["end"], d["speeds"])
        self.dur_label.config(text="输出  " + stamp(self.dst[-1]))
        for name, b in self.method_buttons.items():
            b.set(active=name == d["method"])
        key = d.get("music") or self.path
        self.media.request_audio(key)
        self.render_at = float(np.interp(self.i / self.fps, self.src, self.dst))

    def method(self):
        return self.cut.get("method", "光流")

    def change_method(self, method):
        if not self.path or self.busy:
            return
        self.cut.update(method=method, neural=method == "RIFE")
        self.retime_now()
        self.note(
            {
                "采样": "最近邻取帧 · 不合成中间帧",
                "光流": "双向 DIS 光流 · 实时预览",
                "RIFE": "RIFE · 预览使用小尺寸神经推理，导出使用高精度运动场",
            }[method]
        )

    def trim(self, left):
        if not self.path or self.busy:
            return
        d = self.cut
        gap = 1 / self.fps
        if left is None:
            d.update(start=0, end=self.n / self.fps)
        elif left:
            d["start"] = max(0, min(d["end"] - gap, self.i / self.fps))
        else:
            d["end"] = min(
                self.n / self.fps, max(d["start"] + gap, (self.i + 1) / self.fps)
            )
        if not d["start"] < d["hero"] < d["end"]:
            d["hero"] = (d["start"] + d["end"]) / 2
        self.retime_now()
        self.seek_in()
        self.refresh_library()

    def reset_speed(self):
        if not self.path or self.busy:
            return
        self.cut.pop("pre_beat", None)
        self.cut["speeds"] = [1.0] * 5
        self.retime_now()

    def retime_now(self):
        self.clock_update()
        if self.keys:
            self.update()
        self.refresh_library()
        self.drawtime()
        if self.playing:
            self.request(True)
        elif not self.busy:
            self.request(False)

    def music(self):
        if not self.path:
            return
        path = fd.askopenfilename(
            filetypes=[("配乐", "*.mp3 *.wav *.flac *.m4a *.aac")]
        )
        if path:
            self.set_music(path)

    def set_music(self, path):
        if not self.path or self.busy:
            return
        if not self.cut.get("music"):
            self.cut["original_sound"] = self.cut.get("sound", True)
        if not path and "pre_beat" in self.cut:
            self.cut["speeds"] = self.cut.pop("pre_beat")
        self.cut.update(music=path, sound=not bool(path), beats_on=True)
        self.media.request_audio(path)
        self.retime_now()
        self.note(
            "鼓点来自配乐，点击波形标记高光，再点一键卡点"
            if path
            else "原片音轨 · 跟随变速"
        )

    def align(self):
        if not self.path or self.busy:
            return
        d = self.cut
        if not d.get("speed_on", True) or not d.get("beats_on", True):
            self.note("请先在「轨道」中启用曲线变速和配乐卡点")
            return
        if not d.get("music"):
            self.set_music(rhythm.DEMO)
        beats = self.getbeats()
        if not len(beats):
            self.note("正在读取配乐或未检测到清晰鼓点")
            return
        if not d["start"] < d["hero"] < d["end"]:
            d["hero"] = (d["start"] + d["end"]) / 2
        v, t, g = rhythm.align(d["start"], d["end"], d["hero"], d["speeds"], beats)
        d.setdefault("pre_beat", d["speeds"].copy())
        d["speeds"] = v
        self.retime_now()
        self.note(
            f"高光落在 {t[0]:.3f} 秒  ·  鼓点偏差 {abs(t[0] - g[0]) * 1000:.0f} ms"
        )

    def getbeats(self):
        path = retime.effective(self.cut).get("music")
        if path == rhythm.DEMO:
            return rhythm.detect(path, self.dst[-1] + 1)
        return self.media.beats.get(path, [])

    def toggle_audio(self):
        self.sound_enabled = not self.sound_enabled
        self.audio_btn.set(icon="audio" if self.sound_enabled else "mute")
        if self.playing:
            self.request(True)

    def request(self, playing, at=None):
        if not self.path or self.busy:
            return
        if at is not None:
            self.render_at = at
        d = retime.effective(self.cut)
        self.playing = playing
        self.pb.set(icon="pause" if playing else "play")
        self.media.submit(
            self.dst,
            self.src,
            self.render_at,
            self.method(),
            self.ms,
            getattr(self, "size", None),
            d.get("music") if self.sound_enabled else "",
            d.get("sound", True) and self.sound_enabled,
            playing,
        )
        self.seq = self.media.generation
        self.frame_seen = -1
        self.live = None
        if playing:
            self.note("缓冲预览…")

    def toggle(self):
        if not self.path or self.busy:
            return
        if self.playing:
            self.stop()
            return
        if self.render_at >= self.dst[-1] - 1 / 60:
            self.render_at = 0
        self.request(True)

    def stop(self):
        if getattr(self, "fast_clock", False):
            import ctypes

            ctypes.windll.winmm.timeEndPeriod(1)
            self.fast_clock = False
        if self.media:
            self.media.stop()
        self.seq = None
        self.playing = False
        self.pb.set(icon="play")

    def seek_in(self):
        if not self.path:
            return
        from engine import interval

        self.goto(interval(self.cut, self.n, self.fps)[0], exact=True)

    def ensure_kept(self):
        if not self.path:
            return True
        from engine import interval

        lo, hi = interval(self.cut, self.n, self.fps)
        if lo <= self.i < hi:
            return True
        self.seek_in()
        self.note("已定位到保留片段的入点，请在当前帧选取目标")
        return False

    def goto(self, i, exact=False):
        if not self.path:
            return
        self.stop()
        i = max(0, min(self.n - 1, int(i)))
        self.render_at = float(np.interp(i / self.fps, self.src, self.dst))
        if i < len(self.media.frames):
            self.f = cv.imdecode(self.media.frames[i], cv.IMREAD_COLOR)
            self.i = i
            self.live = None
            self.draw()
            self.playhead()
        elif self.i == i:
            self.live = None
            self.draw()
            self.playhead()
        elif not exact and self.cut["start"] <= i / self.fps < self.cut["end"]:
            self.request(False)
        else:
            self.cap.set(1, i)
            ok, f = self.cap.read()
            if ok:
                self.f = f
                self.i = i
                self.live = None
                self.draw()
                self.playhead()

    def step(self, direction):
        if not self.path:
            return
        self.request(
            False,
            np.clip((round(self.render_at * 60) + direction) / 60, 0, self.dst[-1]),
        )

    def pump(self):
        self.pump_timer = self.r.after(
            3 if self.playing or self.seq is not None else 45, self.pump
        )
        m = self.media
        if not m:
            return
        while not m.errors.empty():
            msg = m.errors.get()
            if msg.startswith("预览失败"):
                self.stop()
            self.note(msg)
        if not self.cut:
            return
        key = retime.effective(self.cut).get("music") or self.path
        state = (key, len(m.peaks.get(key, ())), len(m.beats.get(key, ())))
        if state != self.wave_id:
            self.wave_id = state
            self.drawtime()
        percent = int(len(m.frames) * 100 / m.n)
        if (not self.was_ready and m.ready) or percent >= self.last_buffer + 12:
            self.was_ready = m.ready
            self.last_buffer = percent
            if m.frames:
                # The worker can append frames while we build this snapshot.
                self.strip_count = min(len(m.frames), self.n)
                self.frames = [
                    cv.resize(
                        cv.imdecode(m.frames[k], 1),
                        (max(6, min(200, round(42 * self.W / self.H))), 42),
                    )
                    for k in np.linspace(
                        0, self.strip_count - 1, min(100, self.strip_count)
                    ).astype(int)
                ]
                self.fullstrip = None
                self.drawtime()
            self.cache_label.config(
                text=f"代理 {percent}%"
                if not m.ready
                else "代理就绪"
                if percent == 100
                else "分段预览"
            )
        item = m.take_due()
        if item and item[0] == self.seq and self.frame_seen != item[1]:
            _, frame, i, raw, after, af = item
            if self.playing and m.t0 is None:
                audio = preview.start_sound(af)
                m.t0 = time.perf_counter()
                if os.name == "nt" and not getattr(self, "fast_clock", False):
                    import ctypes

                    self.fast_clock = ctypes.windll.winmm.timeBeginPeriod(1) == 0
                self.note(
                    "实时预览   ·   "
                    + m.method
                    + ("   ·   音频同步" if audio else "   ·   静音")
                )
            self.frame_seen = frame
            self.render_at = frame / 60
            self.f = raw
            self.live = after
            self.i = i
            self.draw()
            self.playhead()
            if self.playing:
                self.preview_calls += 1
                m.metrics.append((time.perf_counter(), frame))
                if len(m.metrics) >= 30 and len(m.metrics) % 15 == 0:
                    n = min(60, len(m.metrics) - 1)
                    fps = n / max(0.01, m.metrics[-1][0] - m.metrics[-1 - n][0])
                    self.cache_label.config(text=f"{m.method}  ·  {fps:.1f} fps")
            else:
                self.seq = None
        if self.playing and m.t0 and time.perf_counter() - m.t0 + m.offset >= m.total:
            self.stop()
            self.render_at = m.total
            self.note("播放完成")
            self.playhead()

    def playhead(self):
        c = self.timeline
        c.delete("head")
        if not self.path or not hasattr(self, "lane"):
            return
        x = self.xat(self.i / self.fps)
        if self.curve_lane:
            c.create_line(x, 10, x, self.speed_y - 3, fill=FG, width=2, tags="head")
            c.create_line(
                x, self.motion_y, x, self.motion_y + 25, fill=FG, width=2, tags="head"
            )
            a, b = self.curve_lane
            t = self.i / self.fps
            if self.cut["start"] <= t < self.cut["end"]:
                cx = np.interp(t, [self.cut["start"], self.cut["end"]], [a, b])
                c.create_line(
                    cx, self.speed_y, cx, self.speed_y + 53, fill=DIM, tags="head"
                )
        else:
            c.create_line(x, 10, x, self.motion_y + 25, fill=FG, width=2, tags="head")
        c.tag_raise("rate")
        c.create_polygon(
            x - 6, 1, x + 6, 1, x + 6, 10, x, 17, x - 6, 10, fill=FG, tags="head"
        )
        self.tc.config(text=stamp(self.render_at) + " / " + stamp(self.dst[-1]))

    def xat(self, t):
        return self.lane[0] + self.lane[1] * t * self.fps / self.n

    def sec(self, x):
        return float(
            np.clip((x - self.lane[0]) / self.lane[1], 0, 1) * self.n / self.fps
        )

    def drawtime(self):
        c = self.timeline
        c.delete("all")
        W = c.winfo_width()
        if W < 240:
            return
        left = 122
        w = W - left - 17
        self.lane = left, w
        self.curve_lane = None
        beats, speed = self.shown_lanes
        self.nodes = []
        if self.path and self.cut:
            d = retime.effective(self.cut)
            a, b = d["start"], d["end"]
            x1, x2 = self.xat(a), self.xat(b)
            # Give all five handles their own hit area even on very short trims.
            if speed and x2 - x1 < 224:
                self.curve_lane = (left + 24, left + w - 24)

        def txt(x, y, s, col=DIM, font="Microsoft YaHei UI", a="w", size=9):
            c.create_text(
                x, y, text=s, fill=col, font=(font, -12 if size > 0 else size), anchor=a
            )

        for y, h, title, glyph, col in [
            (26, 46, "视频轨道", "film", FG),
            (76, 38, "音乐卡点", "music", BLUE),
            (self.speed_y, 53, "曲线变速", "curve", BLUE),
            (self.motion_y, 25, "运动轨迹", "beats", DIM),
        ]:
            if (glyph == "curve" and not speed) or (glyph == "music" and not beats):
                continue
            if self.cut and (
                (glyph == "curve" and not self.cut.get("speed_on", True))
                or (glyph == "music" and not self.cut.get("beats_on", True))
            ):
                title = "变速已关" if glyph == "curve" else "卡点已关"
                col = DIM
            ui.rounded(c, left, y, w, h, 6, ui.INK)
            c.create_image(25, y + h / 2, image=ui.symbol(c, glyph, col, PANEL, 18))
            if title == "曲线变速" and self.curve_lane:
                txt(43, y + 16, title, FG, size=-13)
                txt(43, y + 37, "局部放大", BLUE, size=-11)
            else:
                txt(43, y + h / 2, title, FG, size=-13)
        if not self.path or not self.cut:
            for y, title in [
                (49, "拖动两端调整剪辑范围"),
                (95, "点击波形设置高光"),
                (145, "上下拖动节点调整速度"),
                (187, "分析后显示运动轨迹"),
            ]:
                txt(left + w / 2, y, title, ui.DIM, a="center", size=-12)
            return
        for j in range(101):
            x = left + w * j / 100
            c.create_line(
                x, 22, x, 15 if not j % 5 else 19, fill="#767984" if not j % 5 else GRAY
            )
            if not j % 10:
                txt(
                    x,
                    8,
                    stamp(self.n / self.fps * j / 100),
                    FG,
                    "Consolas",
                    "e" if j == 100 else "center",
                    8,
                )
        if self.frames:
            strip_width = max(1, round(w * self.strip_count / self.n))
            if self.fullstrip is None or self.fullstrip.width() != strip_width:
                n = max(1, round(strip_width / self.frames[0].shape[1]))
                strip = np.hstack(
                    [
                        self.frames[i]
                        for i in np.linspace(0, len(self.frames) - 1, n)
                        .round()
                        .astype(int)
                    ]
                )
                self.fullstrip = photo(cv.resize(strip, (strip_width, 42)))
            c.create_image(left, 28, anchor="nw", image=self.fullstrip)
        for l, r in ((left, x1), (x2, left + w)):
            if r > l + 1:
                c.create_rectangle(
                    l, 26, r, 72, fill=ui.LINE, outline="", stipple="gray50"
                )
        c.create_rectangle(x1, 26, x2, 72, outline=BLUE, width=2)
        for x in (x1, x2):
            c.create_rectangle(x - 3, 26, x + 3, 72, fill=ACC, outline="")
            c.create_line(x, 39, x, 59, fill="white")
        if beats:
            music = d.get("music")
            peak = self.media.peaks.get(music or self.path)
            if peak is not None and len(peak):
                xs = np.arange(x1, x2, 2)
                st = a + (xs - x1) * (b - a) / max(1e-9, x2 - x1)
                tt = np.interp(st, self.src, self.dst) if music else st
                ids = (tt * 100).astype(int)
                if music == rhythm.DEMO:
                    ids %= len(peak)
                vals = (
                    np.where(ids < len(peak), peak[np.minimum(ids, len(peak) - 1)], 0)
                    * 16
                )
                if len(xs) > 2:
                    c.create_polygon(
                        *np.c_[
                            np.r_[xs, xs[::-1]], np.r_[95 - vals, 95 + vals[::-1]]
                        ].flatten(),
                        fill="#349bfa",
                        outline="",
                    )
            for t in self.getbeats():
                if t > self.dst[-1]:
                    break
                x = self.xat(np.interp(t, self.dst, self.src))
                c.create_line(
                    x,
                    77,
                    x,
                    114 if self.curve_lane or not speed else 169,
                    fill="#606065",
                    dash=(3, 3),
                )
                c.create_polygon(x - 3, 77, x + 3, 77, x, 83, fill=FG)
            hx = self.xat(d.get("hero", (a + b) / 2))
            c.create_line(
                hx,
                73,
                hx,
                114 if self.curve_lane or not speed else 172,
                fill="#ffbe62",
                width=2,
            )
            c.create_polygon(hx, 77, hx + 6, 84, hx, 91, hx - 6, 84, fill="#ffbe62")
        if speed:
            if self.curve_lane:
                x1, x2 = self.curve_lane
            t = np.linspace(0, 1, 180)

            def y(v):
                return self.speed_y + 47 - 26 * (v - 0.5)

            c.create_line(x1, y(1), x2, y(1), fill="#3b3d49", dash=(4, 4))
            c.create_line(
                *np.c_[
                    x1 + t * (x2 - x1), y(retime.speed_at(t, d["speeds"]))
                ].flatten(),
                fill=BLUE,
                width=2,
                smooth=True,
            )
            self.nodes = []
            for i, v in enumerate(d["speeds"]):
                x = x1 + i * (x2 - x1) / 4
                h = y(v)
                self.nodes.append((x, h))
                c.create_oval(
                    x - 5, h - 5, x + 5, h + 5, outline=BLUE, fill=FG, width=1.5
                )
                label_x = max(left + 20, min(x, left + w - 20))
                label_y = h - 14 if h > self.speed_y + 26 else h + 14
                c.create_rectangle(
                    label_x - 18,
                    label_y - 7,
                    label_x + 18,
                    label_y + 7,
                    fill=ui.INK,
                    outline="",
                    tags="rate",
                )
                c.create_text(
                    label_x,
                    label_y,
                    text=f"{v:.2f}×",
                    font=("Consolas", -12),
                    fill=BLUE if self.handle == i else FG,
                    tags="rate",
                )
        if self.rows is not None and len(self.rows) > 1:
            ids = np.linspace(0, len(self.rows) - 1, min(w, len(self.rows))).astype(int)
            for j, col in enumerate((GREEN, BLUE)):
                val = self.adjusted[ids, j]
                val = val - val.mean()
                c.create_line(
                    *np.c_[
                        np.linspace(left, left + w, len(val)),
                        self.motion_y + 12 - val * 10 / max(1, np.max(abs(val))),
                    ].flatten(),
                    fill=col,
                )
            lo, hi = self.active_span()
            for k in self.active_keys:
                if not lo <= k < hi:
                    continue
                x = self.xat(k / self.fps)
                c.create_polygon(
                    x,
                    self.motion_y + 6,
                    x + 5,
                    self.motion_y + 12,
                    x,
                    self.motion_y + 18,
                    x - 5,
                    self.motion_y + 12,
                    fill="#ffcb69",
                )
            for x in (
                np.flatnonzero(
                    (self.adjusted[ids, 4] < 0.35) & (ids >= lo) & (ids < hi)
                )
                * w
                / len(ids)
                + left
            ):
                c.create_line(x, self.motion_y, x, self.motion_y + 4, fill="#ff8060")
        self.playhead()

    def down(self, ev):
        if not self.path or self.busy:
            return
        if not hasattr(self, "lane") or self.timeline.winfo_width() < 240:
            return
        handle = "seek"
        self.grab_dx = 0
        if self.shown_lanes[1] and self.speed_y <= ev.y <= self.speed_y + 53:
            if not self.nodes or not self.cut.get("speed_on", True):
                return
            handle = min(range(5), key=lambda i: abs(self.nodes[i][0] - ev.x))
            x, y = self.nodes[handle]
            if abs(ev.x - x) > 12 or abs(ev.y - y) > 12:
                return
            self.grab_y = ev.y
            self.grab_rate = retime.effective(self.cut)["speeds"][handle]
        elif self.shown_lanes[0] and 75 <= ev.y <= 114:
            if not self.cut.get("beats_on", True):
                return
            handle = "hero"
        elif 24 <= ev.y <= 74:
            edge = min(
                ("start", "end"), key=lambda k: abs(self.xat(self.cut[k]) - ev.x)
            )
            delta = ev.x - self.xat(self.cut[edge])
            if abs(delta) <= 8:
                handle = edge
                self.grab_dx = delta
        self.resume = self.playing
        self.stop()
        self.handle = handle
        if handle not in ("start", "end"):
            self.scrub(ev)

    def scrub(self, ev):
        if self.handle is None:
            return
        d = self.cut
        t = self.sec(ev.x - self.grab_dx)
        if isinstance(self.handle, int):
            dy = self.grab_y - ev.y
            if not d.get("beats_on", True) and "pre_beat" in d:
                d["speeds"] = d["pre_beat"].copy()
            d.pop("pre_beat", None)
            d["speeds"][self.handle] = (
                round(float(np.clip(self.grab_rate + dy / 26, 0.5, 2)), 2)
                if dy
                else self.grab_rate
            )
            t = d["start"] + (d["end"] - d["start"]) * self.handle / 4
            self.note("拖动速度节点 · 右键恢复常速")
        elif self.handle == "hero":
            d["hero"] = float(np.clip(t, d["start"] + 0.0001, d["end"] - 0.0001))
            self.note("橙色高光 · 点击「一键卡点」对齐最近鼓点")
        elif self.handle == "start":
            t = round(t * self.fps) / self.fps
            d["start"] = max(0, min(d["end"] - 1 / self.fps, t))
        elif self.handle == "end":
            t = round(t * self.fps) / self.fps
            d["end"] = min(self.n / self.fps, max(d["start"] + 1 / self.fps, t))
        if self.handle == "seek" and (t < d["start"] or t >= d["end"]):
            self.goto(round(t * self.fps))
            return
        if self.handle != "seek":
            self.clock_update()
            self.drawtime()
        self.render_at = float(np.interp(t, self.src, self.dst))
        self.request(False)

    def up(self, ev):
        if self.handle is None:
            return
        if self.handle in ("start", "end"):
            d = self.cut
            if not d["start"] < d["hero"] < d["end"]:
                d["hero"] = (d["start"] + d["end"]) / 2
            if self.keys:
                self.update()
            self.drawtime()
            self.seek_in()
            self.refresh_library()
        rate_changed = isinstance(self.handle, int)
        self.handle = None
        if rate_changed:
            self.drawtime()
        if self.resume:
            self.request(True)

    def reset_lane(self, ev):
        if not self.path or self.busy:
            return
        if self.shown_lanes[1] and self.speed_y <= ev.y <= self.speed_y + 53:
            if not self.nodes or not self.cut.get("speed_on", True):
                return
            self.reset_speed()
        elif self.shown_lanes[0] and 75 <= ev.y <= 114:
            if not self.cut.get("beats_on", True):
                return
            self.align()
        elif 24 <= ev.y <= 74:
            self.trim(None)
