import retime, mimo
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog as fd
from tkinter import messagebox as mb
from tkinter import ttk

import engine as e
from engine import cv, np
from providers import LIMITS, SERVICES, suggest

BG = "#131519"
PANEL = "#1d2026"
GRAY = "#30343e"
FG = "#edeef4"
DIM = "#a5adbf"
ACC = "#7765df"
GREEN = "#53e9ac"


def frame(parent, side="top", fill="x", bg=PANEL, expand=False, **kw):
    f = tk.Frame(parent, bg=bg, **kw)
    f.pack(side=side, fill=fill, expand=expand)
    return f


def label(p, s, side="left", color=FG, size=10, bold=False, **kw):
    l = tk.Label(
        p,
        text=s,
        bg=p["bg"],
        fg=color,
        font=("Microsoft YaHei UI", size, "bold" if bold else "normal"),
        **kw,
    )
    l.pack(side=side, padx=7, pady=5)
    return l


def btn(p, s, fn, side="left", bg=GRAY, **kw):
    b = tk.Button(
        p,
        text=s,
        command=fn,
        bg=bg,
        fg=FG,
        activebackground=ACC,
        activeforeground="white",
        bd=0,
        padx=10,
        pady=5,
        cursor="hand2",
        **kw,
    )
    b.pack(side=side, padx=3, pady=4)
    return b


class App:
    def __init__(self, r):
        self.r = r
        r.title("AI Point Stabilizer  0.2.0   /   智能视频稳定器")
        r.configure(bg=BG)
        r.geometry(
            f"{min(1400, r.winfo_screenwidth())}x{min(850, r.winfo_screenheight() - 80)}"
        )
        r.minsize(1080, 660)
        r.option_add("*Font", "{Microsoft YaHei UI} 10")
        self.path = None
        self.paths = []
        self.rows = None
        self.mode = 0
        self.view = 2
        self.split = 0.5
        self.busy = self.playing = False
        self.jobs = queue.Queue()
        self.timer = None
        self.i = 0
        self.points = []
        self.box = None
        self.keys = {}
        self.drag = None
        self.frames = []
        self.ms = None
        bar = frame(r, bg=BG, padx=10, pady=6)
        base = Path(__file__).parent
        self.mark = tk.PhotoImage(file=str(base / "mark.png"))
        r.iconphoto(True, self.mark)
        tk.Label(bar, image=self.mark, bg=BG).pack(side="left")
        label(bar, "AI Point Stabilizer", size=14, bold=True)
        btn(bar, "＋ 导入", self.load)
        btn(bar, "保存项目", self.save)
        btn(bar, "打开项目", self.open_project)
        btn(bar, "  导出视频  ↗ ", self.render, "right", ACC)
        btn(bar, "轻剪辑 · 60 fps", self.edit, "right", ACC)
        btn(bar, "◇  模型服务", self.api, "right")
        st = frame(r, "bottom", bg=BG)
        label(st, "●  CPU 本地跟踪", color=GREEN)
        self.status = label(st, "导入视频，选择跟踪方式后开始分析", color=DIM)
        self.info = label(st, "", "right", DIM)
        self.timeline = tk.Canvas(
            r,
            bg=PANEL,
            height=142,
            highlightthickness=0,
        )
        self.timeline.pack(side="bottom", fill="x", pady=2)
        for k in ["<Button-1>", "<B1-Motion>"]:
            self.timeline.bind(k, self.seek)
        self.timeline.bind("<Configure>", lambda _: self.drawtime())
        left = frame(r, "left", "y", width=202, padx=7, pady=6)
        left.pack_propagate(False)
        label(frame(left), "素材库", bold=True, size=12)
        self.files = tk.Listbox(
            left,
            bg=BG,
            fg=FG,
            selectbackground=ACC,
            bd=0,
            highlightthickness=0,
            height=6,
            exportselection=False,
        )
        self.files.pack(fill="x", pady=7)
        self.files.bind("<<ListboxSelect>>", self.switch)
        tools = frame(left)
        label(tools, "跟踪点", bold=True, size=11)
        btn(tools, "清空", self.clear, "right")
        self.tracklist = label(left, "自动检测画面特征", "top", GREEN, justify="left")
        label(
            left,
            "首帧选点或框选主体\n右键撤销最后一个点\n原始视图 Shift+点击修正\n拖动白线对比效果\n← → 逐帧    空格播放",
            "bottom",
            DIM,
            9,
            justify="left",
        )
        right = frame(r, "right", "y", width=268, padx=10, pady=4)
        right.pack_propagate(False)
        label(frame(right), "稳定设置", bold=True, size=12)
        t = frame(right)
        self.modes = []
        for i, s in enumerate(["自动", "单点", "多点", "AI 框选"]):
            self.modes.append(
                btn(t, s, lambda i=i: self.choose(i), bg=ACC if not i else GRAY)
            )
            self.modes[-1].config(padx=4)
        self.labels = {}
        self.v = {}
        for k, s, val in [
            ("strength", "稳定强度", 85),
            ("smooth", "平滑程度", 55),
            ("keep", "运镜保留", 65),
            ("zoom", "最大放大", 115),
        ]:
            row = frame(right)
            label(row, s, size=9)
            num = label(row, str(val) + "%", "right", DIM, 9)
            self.labels[k] = num
            v = self.v[k] = tk.IntVar(value=val)
            a, b = LIMITS[k]
            tk.Scale(
                right,
                from_=a,
                to=b,
                orient="horizontal",
                variable=v,
                showvalue=0,
                bd=0,
                highlightthickness=0,
                bg=ACC,
                troughcolor=GRAY,
                activebackground=FG,
                width=8,
                sliderlength=14,
                command=lambda x, num=num: (num.config(text=x + "%"), self.update()),
            ).pack(fill="x", padx=7, pady=2)
        for k, s, val in [
            ("lock", "锁定首帧位置（忽略运镜保留）", 0),
            ("rotate", "旋转补偿", 1),
            ("scale", "缩放补偿", 0),
            ("crop", "自动裁切 · 超限镜像填边", 1),
        ]:
            v = self.v[k] = tk.BooleanVar(value=val)
            tk.Checkbutton(
                right,
                text=s,
                variable=v,
                command=self.update,
                fg=FG,
                bg=PANEL,
                selectcolor=ACC,
                activeforeground=FG,
                activebackground=PANEL,
                font=("Microsoft YaHei UI", 9),
            ).pack(anchor="w", pady=1)
        self.start = btn(right, "      ✦   开始分析      ", self.analyze, "top", ACC)
        self.start.pack_configure(fill="x")
        self.crop = label(right, "", "top", GREEN, 9)
        mid = frame(r, "left", "both", BG, True, padx=7)
        tabs = frame(mid, bg=BG)
        self.tabs = []
        for i, s in enumerate(["原始", "稳定后", "对比"]):
            self.tabs.append(
                btn(tabs, s, lambda i=i: self.show(i), bg=ACC if i == 2 else GRAY)
            )
        self.conf = label(tabs, "", "right", GREEN, 9)
        play = frame(mid, "bottom", bg=BG)
        self.tc = label(play, "00:00:00.000", color=DIM)
        btn(play, "|◀", lambda: self.goto(0))
        btn(play, "◀", lambda: self.goto(self.i - 1))
        self.pb = btn(play, " ▶ ", self.toggle)
        btn(play, "▶|", lambda: self.goto(self.i + 1))
        label(play, "静音预览", "right", DIM, 9)
        self.can = tk.Canvas(mid, bg="#0c0e12", highlightthickness=0)
        self.can.pack(fill="both", expand=True)
        self.can.bind("<Configure>", lambda _: self.draw())
        self.can.bind("<Shift-Button-1>", self.correct)
        self.can.bind("<Button-1>", self.press)
        self.can.bind("<B1-Motion>", self.move)
        self.can.bind("<ButtonRelease-1>", self.release)
        self.can.bind("<Button-3>", lambda _: self.undo())
        r.bind("<space>", lambda _: self.toggle())
        r.bind("<Left>", lambda _: self.goto(self.i - 1))
        r.bind("<Right>", lambda _: self.goto(self.i + 1))
        r.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()

    def close(self):
        if self.busy:
            self.cancel = True
            self.note("正在停止任务，请稍后关闭")
            return
        if self.path:
            self.cap.release()
        self.r.destroy()

    def note(self, s):
        self.status.config(text=s)

    def job(self, work, done):
        if self.busy:
            return
        self.busy = True
        self.cancel = False
        self.stop()
        self.start.config(text="取消任务")

        def progress(x):
            if self.cancel:
                raise InterruptedError("任务已取消")
            if time.monotonic() - self.last > 0.15:
                self.jobs.put(("p", x))
                self.last = time.monotonic()

        def run():
            try:
                self.last = 0
                res = work(progress)
                progress(1)
                self.jobs.put((done, res))
            except Exception as exc:
                self.jobs.put(("error", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        self.r.after(75, self.poll)
        if hasattr(self, "pending"):
            p, a = self.pending
            del self.pending
            if self.path == p:
                self.frames = a
                self.drawtime()
        while not self.jobs.empty():
            fn, x = self.jobs.get()
            if fn == "p":
                self.note(f"处理中  {min(x, 1):.1%}")
                continue
            self.busy = False
            self.start.config(text="✦   开始分析")
            if fn == "error":
                self.note("已停止")
                if "取消" not in x:
                    mb.showerror("任务未完成", x)
            else:
                self.note("完成")
                fn(x)

    def load(self, path=None):
        if self.busy:
            return
        if not path:
            path = fd.askopenfilename(
                filetypes=[
                    ("视频", "*.mp4 *.mkv *.mov *.avi *.webm"),
                    ("所有文件", "*"),
                ]
            )
        if not path:
            return
        try:
            self.n, self.fps, self.W, self.H = e.probe(path)
        except Exception as ex:
            mb.showerror("无法导入", str(ex))
            return
        if self.path:
            self.cap.release()
        self.cut = None
        self.path = path
        self.cap = cv.VideoCapture(path)
        self.i = 0
        if path not in self.paths:
            self.paths.append(path)
            self.files.insert("end", Path(path).name)
        self.files.selection_clear(0, "end")
        self.files.selection_set(self.paths.index(path))
        self.info.config(
            text=f"{self.W} × {self.H}    {self.fps:.3f} fps    {self.n} 帧"
        )
        self.frames = []
        self.photo = None
        self.stop()
        self.cap.set(1, 0)
        _, self.f = self.cap.read()
        self.clear()
        self.note("选择自动防抖、首帧选点或 AI 框选")

        def thumbs():
            cap = cv.VideoCapture(path)
            a = []
            try:
                for i in np.linspace(0, self.n - 1, 14).astype(int):
                    if path != self.path:
                        return
                    cap.set(1, int(i))
                    ok, f = cap.read()
                    if ok:
                        a.append(cv.resize(f, (96, 48)))
                if path == self.path:
                    self.pending = (path, a)
            finally:
                cap.release()

        threading.Thread(target=thumbs, daemon=True).start()
        return True

    def switch(self, _):
        ids = self.files.curselection()
        if ids and self.paths[ids[0]] != self.path:
            self.load(self.paths[ids[0]])

    def stop(self):
        if self.timer is not None:
            self.r.after_cancel(self.timer)
            self.timer = None
        self.playing = False
        self.pb.config(text=" ▶ ")

    def goto(self, i):
        self.stop()
        self.read(i)

    def read(self, i):
        if not self.path:
            return
        i = int(np.clip(i, 0, self.n - 1))
        if self.i != i:
            if self.i + 1 != i:
                self.cap.set(1, i)
            ok, f = self.cap.read()
            if not ok:
                return
            self.f = f
            self.i = i
        self.draw()
        self.playhead()

    def toggle(self):
        if not self.path or self.busy:
            return
        if self.playing:
            self.stop()
            return
        if self.i == self.n - 1:
            self.read(0)
        self.playing = True
        self.pb.config(text=" Ⅱ ")
        self.tick()

    def tick(self):
        if not self.playing:
            return
        if self.i >= self.n - 1:
            self.stop()
            return
        t = time.monotonic()
        old = self.i
        self.read(self.i + 1)
        if old == self.i:
            self.stop()
            return
        self.timer = self.r.after(
            max(1, int(1000 / self.fps - (time.monotonic() - t) * 1000)), self.tick
        )

    def choose(self, i):
        if self.busy:
            return
        self.mode = i
        for j, b in enumerate(self.modes):
            b.config(bg=ACC if i == j else GRAY)
        self.show(0)
        self.v["lock"].set(i > 0)
        self.clear()

    def clear(self):
        if self.busy:
            return
        self.points = []
        self.box = None
        self.invalidate()
        self.goto(0)

    def undo(self):
        if self.busy:
            return
        if self.rows is not None:
            self.keys.pop(self.i, None)
            self.update()
            self.drawtime()
            return
        if self.points:
            self.points.pop()
        self.box = None
        self.invalidate()

    def invalidate(self):
        self.keys = {}
        self.rows = self.ms = None
        self.crop.config(text="")
        self.conf.config(text="")
        s = "\n".join(
            f"●  {i + 1:02}      {x:.1%}   {y:.1%}"
            for i, (x, y) in enumerate(self.points[:10])
        )
        self.tracklist.config(
            text=s
            or (
                "◩  ViTTrack"
                if self.box
                else ["自动检测画面特征", "点击首帧", "点击添加跟踪点", "拖动选择目标"][
                    self.mode
                ]
            )
        )
        self.draw()
        self.drawtime()

    def show(self, i):
        self.view = i
        for j, b in enumerate(self.tabs):
            b.config(bg=ACC if i == j else GRAY)
        self.draw()

    def xy(self, event):
        x, y, w, h = self.bounds
        return np.clip([(event.x - x) / w, (event.y - y) / h], 0, 0.9999).tolist()

    def correct(self, event):
        if (
            self.busy
            or self.rows is None
            or not self.mode
            or self.view != 0
            or not self.i
        ):
            self.note("分析后在原始视图 Shift+点击修正主体中心（首帧除外）")
            return
        self.stop()
        self.keys[min(self.i, len(self.rows) - 1)] = self.xy(event)
        self.update()
        self.drawtime()
        self.note("已修正当前位置，右键删除当前修正")

    def press(self, event):
        if not self.path or self.busy:
            return
        self.stop()
        if self.view == 2 and self.rows is not None:
            self.drag = "split"
            self.move(event)
            return
        if self.i or self.view == 1:
            self.note("请回到首帧并选择原始视图")
            return
        p = self.xy(event)
        if self.mode == 3:
            self.drag = p
        elif self.mode:
            self.points = [p] if self.mode == 1 else self.points + [p]
            self.invalidate()

    def move(self, event):
        if not self.drag:
            return
        if self.drag == "split":
            self.split = self.xy(event)[0]
            self.draw()
            return
        x, y, w, h = self.bounds
        self.can.delete("box")
        self.can.create_rectangle(
            x + w * self.drag[0],
            y + h * self.drag[1],
            event.x,
            event.y,
            outline=GREEN,
            width=2,
            tags="box",
        )

    def release(self, event):
        if isinstance(self.drag, list):
            p = np.array(self.xy(event))
            self.box = [*np.minimum(p, self.drag), *abs(p - self.drag)]
            self.invalidate()
        self.drag = None

    def draw(self):
        c = self.can
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        if not self.path:
            c.create_text(W / 2, H / 2 - 28, text="◎", font=("Segoe UI", 42), fill=ACC)
            c.create_text(
                W / 2,
                H / 2 + 36,
                text="导入视频开始跟踪",
                fill=DIM,
                font=("Microsoft YaHei UI", 13),
            )
            return
        k = min(W / self.W, H / self.H)
        w, h = max(1, int(self.W * k)), max(1, int(self.H * k))
        x, y = (W - w) // 2, (H - h) // 2
        self.bounds = x, y, w, h
        f = cv.resize(self.f, (w, h))
        idx = self.i
        if self.ms is not None:
            idx = min(idx, len(self.ms) - 1)
            score = self.rows[idx, 4]
            self.conf.config(
                text=f"跟踪质量  {score:.0%}", fg=GREEN if score > 0.35 else "#ff9169"
            )
            if self.view:
                after = e.warp(f, self.ms[idx], self.size)
                j = int(self.split * w) if self.view == 2 else 0
                f[:, j:] = after[:, j:]
        self.photo = tk.PhotoImage(
            data=cv.imencode(".ppm", f)[1].tobytes(), format="PPM"
        )
        c.create_image(x, y, anchor="nw", image=self.photo)
        if self.ms is not None and self.view == 2:
            c.create_line(x + j, y, x + j, y + h, fill="white", width=2)
            c.create_oval(
                x + j - 12,
                y + h / 2 - 12,
                x + j + 12,
                y + h / 2 + 12,
                fill="white",
                outline="",
            )
            c.create_text(x + j, y + h / 2, text="◀▶", fill=BG)
            for pos, s in [(x + 36, "原始"), (x + w - 36, "稳定后")]:
                c.create_rectangle(
                    pos - 30, y + 8, pos + 30, y + 33, fill=BG, outline=""
                )
                c.create_text(pos, y + 20, text=s, fill=FG)
        if self.i == 0 and self.view != 1:
            for a, b in self.points:
                self.cross(x + w * a, y + h * b)
            if self.box:
                a, b, d, g = self.box
                c.create_rectangle(
                    x + w * a,
                    y + h * b,
                    x + w * (a + d),
                    y + h * (b + g),
                    outline=GREEN,
                    width=2,
                )
        if self.rows is not None and not self.mode == 0:
            trail = self.adjusted[max(0, idx - 30) : idx + 1, :2] / self.size * [w, h]
            if self.view:
                trail = cv.transform(
                    trail[None], e.matrix(self.ms[idx], self.size, w, h)
                )[0]
            trail += [x, y]
            if len(trail) > 1:
                c.create_line(*trail.flatten(), fill=GREEN, width=2)
            self.cross(*trail[-1])
        t = self.i / self.fps
        self.tc.config(
            text=f"{int(t // 3600):02}:{int(t // 60 % 60):02}:{t % 60:06.3f}"
        )

    def cross(self, x, y):
        c = self.can
        c.create_oval(x - 9, y - 9, x + 9, y + 9, outline=GREEN, width=2)
        c.create_line(x - 6, y, x + 6, y, fill="white", width=2)
        c.create_line(x, y - 6, x, y + 6, fill="white", width=2)

    def seek(self, event):
        if self.path:
            self.goto(
                round(
                    (event.x - 108)
                    / max(1, self.timeline.winfo_width() - 116)
                    * (self.n - 1)
                )
            )

    def playhead(self):
        if not self.path:
            return
        c = self.timeline
        c.delete("head")
        x = 108 + (c.winfo_width() - 116) * self.i / max(1, self.n - 1)
        c.create_line(x, 4, x, 140, fill="#ac98ff", width=2, tags="head")
        c.create_polygon(x - 6, 3, x + 6, 3, x, 15, fill="#ac98ff", tags="head")

    def drawtime(self):
        c = self.timeline
        c.delete("all")
        w = max(1, c.winfo_width() - 116)
        for y, s in [(50, "▣   视频轨道"), (108, "∿   运动轨迹")]:
            c.create_text(50, y, text=s, fill=FG)
            c.create_rectangle(108, y - 23, w + 108, y + 23, fill=BG, outline=GRAY)
        if not self.path:
            return
        for j in range(10):
            t = self.n / self.fps * j / 10
            xx = 108 + w * j / 10
            c.create_text(
                xx + 24, 13, text=f"{int(t // 60):02}:{int(t % 60):02}", fill=DIM
            )
        if self.frames:
            img = cv.resize(np.hstack(self.frames), (w, 46))
            self.strip = tk.PhotoImage(
                data=cv.imencode(".ppm", img)[1].tobytes(), format="PPM"
            )
            c.create_image(108, 27, anchor="nw", image=self.strip)
        if self.rows is not None and len(self.rows) > 1:
            ids = np.linspace(0, len(self.rows) - 1, min(w, len(self.rows))).astype(int)
            for k, col in [(0, GREEN), (1, "#aa99ff")]:
                a = self.adjusted[ids, k]
                ys = 108 - (a - np.median(a)) * 21 / max(
                    1, np.max(abs(a - np.median(a)))
                )
                c.create_line(
                    *np.c_[np.linspace(108, w + 108, len(a)), ys].flatten(),
                    fill=col,
                    width=1.4,
                )
            for key in self.keys:
                x = 108 + key * w / (len(self.rows) - 1)
                c.create_polygon(x - 5, 107, x, 100, x + 5, 107, x, 114, fill="#ffcb69")
            for j in np.flatnonzero(self.rows[ids, 4] < 0.35):
                x = 108 + j * w / len(ids)
                c.create_line(x, 83, x, 89, fill="#ff7a60")
        self.playhead()

    def analyze(self):
        if self.busy:
            self.cancel = True
            return
        if not self.path:
            self.load()
            return
        if self.mode and not (self.points or self.box):
            self.note("请先在首帧选择目标")
            self.show(0)
            self.goto(0)
            return
        self.note("正在跟踪…")

        def done(res):
            self.keys = {}
            self.rows, self.size = res
            self.update()
            self.show(2)
            self.drawtime()
            self.note(
                f"分析完成  ·  低质量帧 {sum(self.rows[:, 4] < 0.35)}  ·  拖动白线对比"
            )

        self.job(lambda p: e.track(self.path, self.points, self.box, p), done)

    def update(self):
        if self.rows is None:
            return
        self.adjusted = self.rows.copy()
        if self.keys:
            ids = sorted(self.keys)
            delta = (
                np.array([self.keys[i] for i in ids]) * self.size - self.rows[ids, :2]
            )
            for j in range(2):
                self.adjusted[:, j] += np.interp(
                    np.arange(len(self.rows)), [0] + ids, [0] + list(delta[:, j])
                )
            self.adjusted[ids, 4] = 1.0
        self.ms, z = e.transforms(
            self.adjusted,
            self.size,
            self.fps,
            **{k: v.get() for k, v in self.v.items()},
        )
        self.crop.config(text=f"实际放大  {z:.1%}")
        self.draw()

    def render(self):
        if self.busy:
            return
        if self.ms is None:
            self.note("请先完成分析")
            return
        out = fd.asksaveasfilename(
            defaultextension=".mp4",
            initialfile=Path(self.path).stem + "_stable.mp4",
            filetypes=[("MP4", "*.mp4")],
        )
        if out:
            ms = self.ms
            self.note("正在导出…")
            self.job(
                lambda p: e.export(self.path, out, ms, self.size, p),
                lambda _: mb.showinfo("导出完成", out),
            )

    def save(self):
        if not self.path or self.busy:
            return
        path = fd.asksaveasfilename(
            defaultextension=".aps", filetypes=[("稳定项目", "*.aps")]
        )
        if path:
            data = dict(
                cut=self.cut,
                keys=self.keys,
                path=self.path,
                mode=self.mode,
                points=self.points,
                box=self.box,
                settings={k: v.get() for k, v in self.v.items()},
                rows=None if self.rows is None else self.rows.tolist(),
                size=getattr(self, "size", None),
            )
            Path(path).write_text(json.dumps(data), encoding="utf8")
            self.note("项目已保存")

    def open_project(self, path=None):
        if self.busy:
            return
        path = path or fd.askopenfilename(filetypes=[("稳定项目", "*.aps")])
        if not path:
            return
        try:
            d = json.loads(Path(path).read_text(encoding="utf8"))
            if not Path(d["path"]).is_file():
                raise ValueError("原视频不存在")
            if not self.load(d["path"]):
                return
            self.cut = d.get("cut")
            self.choose(d["mode"])
            self.points = d["points"]
            self.box = d["box"]
            self.invalidate()
            for k, v in d["settings"].items():
                self.v[k].set(v)
                self.labels[k].config(text=str(v) + "%") if k in self.labels else None
            if d["rows"]:
                self.keys = {int(k): v for k, v in d.get("keys", {}).items()}
                self.rows = np.array(d["rows"])
                self.size = d["size"]
                self.update()
                self.drawtime()
            self.note("已打开项目")
        except Exception as ex:
            mb.showerror("项目错误", str(ex))

    def edit(self):
        if self.busy:
            return
        if self.ms is None:
            mb.showinfo("剪辑", "请先导入视频并完成分析")
            return
        self.stop()
        w = tk.Toplevel(self.r)
        w.title("轻剪辑   /   60 fps")
        w.transient(self.r)
        w.grab_set()
        w.configure(bg=PANEL, padx=14, pady=10)
        dur = self.n / self.fps
        data = self.cut or dict(start=0, end=dur, speeds=[1.0] * 5, reason="")
        speeds = data["speeds"].copy()
        head = frame(w)
        label(head, "曲线变速", size=14, bold=True)
        info = label(head, "", "right", GREEN, 10)
        row = frame(w)

        def field(text, value, width=8, secret=False):
            label(row, text, size=9)
            v = tk.StringVar(value=str(value))
            ent = tk.Entry(
                row,
                textvariable=v,
                width=width,
                bg=BG,
                fg=FG,
                bd=5,
                relief="flat",
                insertbackground=FG,
                show="*" if secret else "",
            )
            ent.pack(side="left")
            return v

        start = field("入点 / 秒", round(data["start"], 4))
        btn(row, "用当前帧", lambda: start.set(round(self.i / self.fps, 4)))
        end = field("出点 / 秒", round(data["end"], 4))
        btn(row, "用当前帧", lambda: end.set(round((self.i + 1) / self.fps, 4)))
        btn(row, "全片", lambda: (start.set(0), end.set(round(dur, 4))))
        graph = tk.Canvas(w, width=760, height=218, bg=BG, highlightthickness=0)
        graph.pack(fill="x", pady=6)

        def values():
            a = float(start.get())
            b = float(end.get())
            if not (0 <= a < b <= dur + 0.001):
                raise ValueError("请检查入点和出点")
            return a, min(b, dur)

        def draw(*args):
            graph.delete("all")
            try:
                a, b = values()
            except ValueError:
                info.config(text="入出点无效")
                return
            info.config(
                text=f"原片 {dur:.2f} s     →     输出 {retime.clock(a, b, speeds)[0][-1]:.2f} s    ·   60 fps"
            )
            for v in [0.5, 1, 1.5, 2]:
                y = 222 - 98 * v
                graph.create_line(52, y, 720, y, fill=GRAY)
                graph.create_text(25, y, text=f"{v:.1f}×", fill=DIM)
            t = np.linspace(0, 1, 201)
            graph.create_line(
                *np.c_[52 + t * 668, 222 - 98 * retime.speed_at(t, speeds)].flatten(),
                fill=GREEN,
                width=3,
            )
            for i, v in enumerate(speeds):
                x = 52 + i * 167
                y = 222 - 98 * v
                graph.create_line(x, 26, x, 175, fill="#383e49", dash=(3, 4))
                graph.create_oval(
                    x - 7, y - 7, x + 7, y + 7, fill=ACC, outline="white", width=2
                )
                graph.create_text(x, y - 16, text=f"{v:.2f}×", fill=FG)
                graph.create_text(x, 200, text=f"{a + (b - a) * i / 4:.2f}s", fill=DIM)

        def drag(event):
            i = max(0, min(4, round((event.x - 52) / 167)))
            speeds[i] = round(max(0.5, min(2, (222 - event.y) / 98)), 2)
            draw()

        graph.bind("<Button-1>", drag)
        graph.bind("<B1-Motion>", drag)
        for v in (start, end):
            v.trace_add("write", draw)
        draw()
        row = frame(w)

        def preset(v):
            speeds[:] = v
            draw()

        for name, v in [
            ("常速", [1] * 5),
            ("慢动作", [0.5] * 5),
            ("先快后慢", [1, 1.5, 0.5, 1.2, 1]),
            ("渐入", [0.5, 0.6, 1, 1, 1]),
        ]:
            btn(row, name, lambda v=v: preset(v))
        label(row, "上下拖动五个节点调整倍率", "right", DIM, 9)
        row = frame(w)
        label(row, "MiMo 智能剪辑", bold=True)
        key = field("API Key", "", 24, True)
        goal = field("要求", "突出运镜转折", 20)
        message = tk.Label(
            w,
            bg=PANEL,
            fg=DIM,
            wraplength=730,
            justify="left",
            height=3,
            anchor="w",
            text=data.get("reason")
            or "仅向小米发送运动统计和文字要求。视频与声音留在本机，密钥不保存。",
        )
        message.pack(fill="x")

        def ask():
            if self.busy:
                return
            token = key.get().strip()
            task = goal.get()
            if not token:
                message.config(text="请填写 MiMo API Key")
                return

            def done(d):
                if not w.winfo_exists():
                    return
                start.set(d["start"])
                end.set(d["end"])
                preset(d["speeds"])
                message.config(text=d["reason"])

            key.set("")
            message.config(text="MiMo 正在分析运动轨迹…")
            self.job(
                lambda p: mimo.recommend(self.adjusted, self.fps, token, task), done
            )

        btn(row, "生成建议", ask, "right", ACC)
        row = frame(w)
        sound = tk.BooleanVar(value=data.get("sound", True))
        full = tk.BooleanVar(value=data.get("full", False))
        for title, v in [
            ("保留原声（随速变调）", sound),
            ("原分辨率（默认长边 1920）", full),
        ]:
            tk.Checkbutton(
                row,
                text=title,
                bg=PANEL,
                fg=FG,
                selectcolor=ACC,
                activebackground=PANEL,
                activeforeground=FG,
                variable=v,
            ).pack(side="left")

        def apply(render):
            if self.busy:
                return
            try:
                a, b = values()
            except ValueError as ex:
                mb.showerror("参数错误", str(ex), parent=w)
                return
            self.cut = dict(
                start=a,
                end=b,
                speeds=speeds.copy(),
                sound=sound.get(),
                full=full.get(),
                reason=message.cget("text"),
            )
            if render:
                out = fd.asksaveasfilename(
                    parent=w,
                    defaultextension=".mp4",
                    initialfile=Path(self.path).stem + "_60fps.mp4",
                    filetypes=[("MP4", "*.mp4")],
                )
                if not out:
                    return
                ms = self.ms
                limit = 0 if full.get() else 1920
                audio = sound.get()
                self.job(
                    lambda p: retime.render(
                        self.path, out, ms, self.size, a, b, speeds, p, limit, audio
                    ),
                    lambda stats: mb.showinfo(
                        "60 fps 导出完成",
                        f"{out}\\n共 {stats[0]} 帧，光流合成 {stats[1]} 帧",
                    ),
                )
            else:
                self.note("曲线已保存到当前项目，导出变速请使用轻剪辑窗口")
            w.destroy()

        btn(row, "导出 60 fps", lambda: apply(True), "right", ACC)
        btn(row, "应用曲线", lambda: apply(False), "right")

    def api(self):
        if self.busy:
            return
        w = tk.Toplevel(self.r)
        w.title("模型服务  /  智能调参")
        w.config(bg=PANEL, padx=18, pady=12)
        w.transient(self.r)
        w.grab_set()
        label(w, "模型服务   ·   智能调参", "top", FG, 14, True)
        label(
            w,
            "仅发送下方文字和参数定义，不上传视频。密钥仅在此窗口使用。",
            "top",
            DIM,
            9,
        )
        choice = ttk.Combobox(w, values=list(SERVICES), state="readonly")
        choice.pack(fill="x", pady=6)
        fields = []
        for title in ["服务地址", "模型 ID", "API Key", "调参要求"]:
            row = frame(w, pady=5)
            label(row, title)
            entry = tk.Entry(
                row,
                width=50,
                bg=BG,
                fg=FG,
                insertbackground=FG,
                bd=6,
                relief="flat",
                show="*" if title == "API Key" else "",
            )
            entry.pack(side="right")
            fields.append(entry)

        def load(_=None):
            for item, val in zip(fields, (*SERVICES[choice.get()], "")):
                item.delete(0, "end")
                item.insert(0, val)

        choice.bind("<<ComboboxSelected>>", load)
        choice.current(0)
        load()
        fields[3].insert(0, "减少手持抖动，保留横向运镜，最多放大 12%")

        def apply():
            args = [choice.get()] + [f.get().strip() for f in fields]

            def done(params):
                for k, v in params.items():
                    self.v[k].set(v)
                    self.labels[k].config(
                        text=str(v) + "%"
                    ) if k in self.labels else None
                self.update()
                self.note("模型参数已应用")

            w.destroy()
            self.note("等待模型响应…")
            self.job(lambda p: suggest(*args), done)

        btn(w, "发送文字并应用建议", apply, "top", ACC)


if __name__ == "__main__":
    import ctypes

    if os.name == "nt":
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    app = App(root)
    if len(sys.argv) > 1:
        if sys.argv[1].lower().endswith(".aps"):
            app.open_project(sys.argv[1])
        else:
            app.load(sys.argv[1])
    root.mainloop()
