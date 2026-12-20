import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
import vision, rhythm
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


from studio import Studio


# Tracking selects landmarks. Presets select which motion is compensated.
PROFILES = {
    "手持轻稳": (80, 42, 92, 110, False, True, False),
    "步行强稳": (100, 80, 85, 121, False, True, True),
    "横移跟拍": (95, 55, 100, 115, False, True, False),
    "定机位": (100, 85, 0, 122, True, True, True),
    "低裁切": (72, 38, 100, 106, False, True, False),
    "商品环绕": (100, 70, 100, 130, True, True, True),
    "盒装防抖": (100, 70, 100, 126, True, True, True),
}


class App(Studio):
    def __init__(self, r):
        self.r = r
        r.title("AI Point Stabilizer  0.5.0   /   智能视频稳定器")
        r.configure(bg=BG)
        r.geometry(
            f"{min(1550, r.winfo_screenwidth())}x{min(945, r.winfo_screenheight() - 80)}"
        )
        self.small = r.winfo_screenheight() < 880
        r.minsize(1080, 655 if self.small else 780)
        r.option_add("*Font", "{Microsoft YaHei UI} 10")
        self.path = None
        self.paths = []
        self.rows = None
        self.mode = 0
        self.view = 2

        self.split = 0.5
        self.busy = self.playing = False
        self.jobs = queue.Queue()
        self.saved = {}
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
        for name, items in [
            (
                "文件",
                [
                    ("导入视频", self.load),
                    ("打开项目", self.open_project),
                    ("保存项目", self.save),
                    ("原速稳定导出", self.render),
                ],
            ),
            (
                "编辑",
                [
                    ("曲线与 AI 剪辑", self.edit),
                    ("重置倍率", self.reset_speed),
                    ("恢复全片", lambda: self.trim(None)),
                ],
            ),
            (
                "视图",
                [
                    ("原始", lambda: self.show(0)),
                    ("稳定后", lambda: self.show(1)),
                    ("对比", lambda: self.show(2)),
                    ("跟踪标记", self.overlay),
                ],
            ),
            ("设置", [("模型服务", self.api), ("预览声音", self.toggle_audio)]),
        ]:
            b = tk.Menubutton(
                bar,
                text=name,
                bg=BG,
                fg=FG,
                activebackground=GRAY,
                activeforeground=FG,
                padx=12,
                relief="flat",
            )
            menu = tk.Menu(
                b,
                tearoff=False,
                bg=PANEL,
                fg=FG,
                activebackground=ACC,
                activeforeground=FG,
            )
            for text, cmd in items:
                menu.add_command(label=text, command=cmd)
            b.config(menu=menu)
            b.pack(side="left")
        btn(bar, "   导出视频  ↗  ", self.export_timeline, "right", ACC)
        btn(bar, "☁  模型服务", self.api, "right")
        btn(bar, "✦  AI 剪辑", self.edit, "right")
        st = frame(r, "bottom", bg=BG)
        label(st, "●   本地模式", color=GREEN)
        self.cache_label = label(st, "GPU 自动  ·  轻量预览", color=DIM, size=9)
        self.info = label(st, "", "right", DIM, 9)
        self.status = label(st, "导入视频或打开项目", color=DIM, size=9)
        self.timeline_init(r)
        left = frame(r, "left", "y", width=224 if self.small else 230, padx=9, pady=6)
        left.pack_propagate(False)
        shelf_head = frame(left)
        label(shelf_head, "素材库", bold=True, size=12)
        btn(shelf_head, "＋", self.load, "right", PANEL)
        self.library(left)
        frame(left, height=1, bg=GRAY)
        tools = frame(left)
        label(tools, "跟踪点", bold=True, size=11)
        btn(tools, "清空", self.clear, "right")
        self.tracklist = label(
            left, "自动检测画面特征", "top", GREEN, justify="left", anchor="w"
        )
        self.tracklist.pack_configure(fill="x")
        self.tracking_info = label(left, "", "top", DIM, 9, justify="left", anchor="w")
        self.tracking_info.pack_configure(fill="x")
        self.tracklist.config(wraplength=184)

        btn(left, "打开项目", self.open_project, "bottom", GRAY).pack_configure(
            fill="x"
        )
        btn(left, "保存项目", self.save, "bottom", GRAY).pack_configure(fill="x")
        right = frame(
            r, "right", "y", width=274 if self.small else 285, padx=12, pady=5
        )
        right.pack_propagate(False)
        heading = frame(right)
        label(heading, "稳定设置", bold=True, size=12)
        self.profile = tk.StringVar(value="自定义")
        picker = tk.OptionMenu(
            heading, self.profile, *PROFILES.keys(), command=self.use_profile
        )
        picker.configure(
            bg=GRAY,
            fg=FG,
            bd=0,
            highlightthickness=0,
            activebackground=ACC,
            activeforeground=FG,
            width=9,
        )
        picker["menu"].configure(
            bg=PANEL, fg=FG, activebackground=ACC, activeforeground=FG, bd=0
        )
        picker.pack(side="right", padx=2, pady=2)
        t = frame(right)
        label(t, "稳定模式", size=9, color=DIM)
        self.modes = []
        for i, s in enumerate(["全局防抖", "单点", "多点", "AI 框选", "商品锁定"]):
            if i == 1:
                tools = frame(right)
                tools.pack_configure(pady=4)
            large = i in (0, 4)
            b = btn(
                t if large else tools,
                s if large else ["", "⊕    单点", "△    多点", "⛶    框选"][i],
                lambda i=i: self.choose(i),
                bg=ACC if not i else GRAY,
            )
            b.config(padx=6, pady=5 if large else 8, font=("Microsoft YaHei UI", 9))
            b.pack_configure(expand=True, fill="x")
            self.modes.append(b)
        frame(right, height=1, bg=GRAY)
        self.labels = {}
        self.v = {}
        for k, s, val in [
            ("strength", "稳定强度", 85),
            ("smooth", "平滑程度", 55),
            ("keep", "运镜保留", 65),
            ("zoom", "最大放大", 115),
        ]:
            row = frame(right)
            label(row, s, size=10)
            row.pack_configure(pady=0 if self.small else 4)
            num = label(row, str(val) + "%", "right", DIM, 9)
            num.config(bg=BG, fg=FG, width=5, pady=3)
            self.labels[k] = num
            v = self.v[k] = tk.IntVar(value=val)
            a, b = LIMITS[k]
            self.slider(row, v, a, b, num)
        checks = frame(right, pady=5)
        for k, s, val in [
            ("lock", "位置锁定", 0),
            ("rotate", "旋转补偿", 1),
            ("scale", "缩放补偿 · Z 轴", 0),
            ("crop", "自动裁切", 1),
        ]:
            v = self.v[k] = tk.BooleanVar(value=val)
            tk.Checkbutton(
                checks,
                text=s,
                variable=v,
                command=self.update,
                fg=FG,
                bg=PANEL,
                selectcolor=ACC,
                activeforeground=FG,
                activebackground=PANEL,
                font=("Microsoft YaHei UI", 9),
            ).grid(
                row=int(k in ("scale", "crop")),
                column=int(k in ("rotate", "crop")),
                sticky="w",
                pady=2,
            )
        self.start = btn(right, "      ✦   开始分析      ", self.analyze, "bottom", ACC)
        self.start.pack_configure(fill="x")
        self.crop = label(right, "", "bottom", GREEN, 9)
        if not self.small:
            self.tip = label(
                right,
                "拖动紫色节点调整倍率\n点击波形设置高光，右键卡点",
                "top",
                DIM,
                9,
                justify="left",
            )

        mid = frame(r, "left", "both", BG, True, padx=7)
        tabs = frame(mid, bg=BG)
        self.conf = label(tabs, "", "right", GREEN, 9)
        self.hudbtn = btn(tabs, "◎  标记", self.overlay, bg=GRAY)
        self.tabs = []
        seg = frame(tabs, "left", "none", BG, True)
        for i, s in enumerate(["  原始  ", " 稳定后 ", "  划线  ", "  并排  "]):
            self.tabs.append(
                btn(seg, s, lambda i=i: self.show(i), bg=ACC if i == 2 else GRAY)
            )
        play = frame(mid, "bottom", bg=BG, pady=3)
        self.tc = label(play, "00:00.00 / 00:00.00", color=FG, size=9)
        self.audio_btn = btn(play, "♫  有声", self.toggle_audio, "right", BG)
        buttons = frame(play, "left", "none", BG, True)
        btn(buttons, "|◀", lambda: self.goto(0), bg=BG)
        btn(buttons, "◀", lambda: self.step(-1), bg=BG)
        self.pb = btn(buttons, " ▶ ", self.toggle, bg=GRAY)
        btn(buttons, "▶|", lambda: self.step(1), bg=BG)
        btn(buttons, "↺", lambda: self.request(True, 0) if self.path else None, bg=BG)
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
        self.last_error = ""
        r.report_callback_exception = self.ui_error
        self.poll()

    def ui_error(self, kind, value, tb):
        import traceback

        location = traceback.extract_tb(tb)[-1]
        self.last_error = f"{kind.__name__} · {location.name} 第 {location.lineno} 行"
        self.note("界面操作未完成  " + self.last_error)
        try:
            path = Path(os.getenv("LOCALAPPDATA", Path.home())) / "AIPointStabilizer"
            path.mkdir(exist_ok=True, parents=True)
            (path / "last-error.txt").write_text(self.last_error, encoding="utf8")
        except OSError:
            pass

    def close(self):
        if self.busy:
            self.cancel = True
            self.note("正在停止任务，请稍后关闭")
            return
        if self.path:
            self.cap.release()
        self.stop()
        if self.media:
            self.media.close()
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
                    self.note("任务未完成 · " + x[:85])
                    if (
                        getattr(self, "editor_status", None) is not None
                        and self.editor_status.winfo_exists()
                    ):
                        self.editor_status.config(text=x[:180])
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
            self.stop()
            self.cap.release()
        self.cut = None
        self.path = path
        self.cap = cv.VideoCapture(path)
        self.i = 0
        _, self.f = self.cap.read()
        self.media_init()
        self.info.config(
            text=f"{self.W} × {self.H}    {self.fps:.3f} fps    {self.n} 帧"
        )
        self.frames = []
        self.photo = None
        self.stop()
        self.clear()
        self.show(3 if self.H > self.W else 2)
        self.note("选择自动防抖、首帧选点或 AI 框选")

        return True

    def overlay(self):
        self.hud = not self.hud
        self.hudbtn.config(fg=FG if self.hud else DIM)
        self.draw()

    def use_profile(self, name):
        if self.busy:
            return
        product = name in ("商品环绕", "盒装防抖")
        if product != (self.mode == 4):
            self.choose(4 if product else 0)
        self.profile.set(name)
        for k, v in zip(
            ("strength", "smooth", "keep", "zoom", "lock", "rotate", "scale", "crop"),
            (*PROFILES[name], True),
        ):
            self.v[k].set(v)
            if k in self.labels:
                self.labels[k].config(text=f"{v}%")
        if self.rows is not None:
            self.update()
        elif product:
            self.note("在首帧框选商品主体。透明玻璃瓶请框瓶盖。")
        else:
            self.note("已应用 " + name + "  ·  点击开始分析")

    def choose(self, i):
        if self.busy:
            return
        self.mode = i
        self.profile.set("商品环绕" if i == 4 else "自定义")
        for j, b in enumerate(self.modes):
            b.config(bg=ACC if i == j else GRAY)
        self.show(0)
        self.v["lock"].set(i > 0)
        if i == 4:
            for k, v in dict(
                rotate=True,
                scale=True,
                crop=True,
                strength=100,
                zoom=130,
                smooth=70,
                keep=100,
            ).items():
                self.v[k].set(v)
                if k in self.labels:
                    self.labels[k].config(text=f"{v}%")
            self.note("框住商品或稳定的彩色标志，例如瓶盖。构图会自动平衡左右裁切。")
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
        self.live = None
        self.keys = {}
        self.rows = self.ms = None
        self.tracking_info.config(text="")
        self.crop.config(text="")
        self.conf.config(text="")
        s = "\n".join(
            f"●  {i + 1:02}      {x:.1%}   {y:.1%}"
            for i, (x, y) in enumerate(self.points[:10])
        )
        self.tracklist.config(
            text=s
            or (
                ("◩  商品锁定" if self.mode == 4 else "◩  ViTTrack")
                if self.box
                else [
                    "自动检测画面特征",
                    "点击首帧",
                    "点击添加跟踪点",
                    "拖动选择目标",
                    "框选商品或彩色标志",
                ][self.mode]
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
        if self.mode in (3, 4):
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
        pair = self.view == 3 and self.ms is not None
        k = min((W - 10) / 2 / self.W if pair else W / self.W, H / self.H)
        w, h = max(1, int(self.W * k)), max(1, int(self.H * k))
        x, y = (W - w) // 2, (H - h) // 2
        if pair:
            x = (W + 8) // 2
        self.bounds = x, y, w, h
        f = cv.resize(self.f, (w, h))
        if pair:
            self.leftimg = tk.PhotoImage(
                data=cv.imencode(".ppm", f)[1].tobytes(), format="PPM"
            )
            c.create_image(x - w - 8, y, anchor="nw", image=self.leftimg)
        if self.ms is None and self.live is not None and self.view != 0:
            f = cv.resize(self.live, (w, h))
        idx = self.i
        if self.ms is not None:
            idx = min(idx, len(self.ms) - 1)
            score = self.rows[idx, 4]
            self.conf.config(
                text=f"质量  {score:.0%}", fg=GREEN if score > 0.35 else "#ff9169"
            )
            if self.view:
                after = (
                    cv.resize(self.live, (w, h))
                    if self.live is not None
                    else e.warp(f, self.ms[idx], self.size)
                )
                j = int(self.split * w) if self.view == 2 else 0
                f[:, j:] = after[:, j:]
        self.photo = tk.PhotoImage(
            data=cv.imencode(".ppm", f)[1].tobytes(), format="PPM"
        )
        c.create_image(x, y, anchor="nw", image=self.photo)
        if pair:
            for i, (xx, txt) in enumerate([(x - w - 8, "原始"), (x, "稳定后")]):
                c.create_rectangle(xx + 8, y + 8, xx + 75, y + 33, fill=BG, outline="")
                c.create_text(xx + 41, y + 20, text=txt, fill=GREEN if i else FG)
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
        if self.hud and self.i == 0 and (self.view == 0 or self.ms is None):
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
        if self.hud and self.rows is not None and self.mode != 0:
            trail = self.adjusted[max(0, idx - 30) : idx + 1, :2] / self.size * [w, h]
            if self.view:
                trail = cv.transform(
                    trail[None], e.matrix(self.ms[idx], self.size, w, h)
                )[0]
            trail += [x, y]
            if len(trail) > 1:
                c.create_line(*trail.flatten(), fill=GREEN, width=2)
            self.cross(*trail[-1])
            if self.box:
                cx, cy = trail[-1]
                z = np.linalg.norm(self.ms[idx, 0, :2]) if self.view else 1
                dx, dy = self.box[2] * w * z / 2, self.box[3] * h * z / 2
                for a in (-1, 1):
                    for b in (-1, 1):
                        X, Y = cx + a * dx, cy + b * dy
                        c.create_line(
                            X - a * 14, Y, X, Y, X, Y - b * 14, width=3, fill=GREEN
                        )
        from studio import stamp

        self.tc.config(text=stamp(self.render_at) + " / " + stamp(self.dst[-1]))

    def cross(self, x, y):
        c = self.can
        c.create_oval(x - 9, y - 9, x + 9, y + 9, outline=GREEN, width=2)
        c.create_line(x - 6, y, x + 6, y, fill="white", width=2)
        c.create_line(x, y - 6, x, y + 6, fill="white", width=2)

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
            self.show(3 if self.H > self.W else 2)
            self.drawtime()
            self.note(
                f"分析完成  ·  低质量帧 {sum(self.rows[:, 4] < 0.35)}  ·  拖动白线对比"
            )

        self.job(
            lambda p: e.track(
                self.path, self.points, self.box, p, product=self.mode == 4
            ),
            done,
        )

    def update(self):
        if self.rows is None:
            return
        self.live = None
        self.adjusted = self.rows.copy()
        self.tracking_info.config(
            text=f"分析帧数     {len(self.rows):,}\n平均质量     {np.mean(self.rows[:, 4]):.1%}\n手动修正     {len(self.keys)} 帧"
        )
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
            product=self.mode == 4,
            profile=self.profile.get(),
            **{k: v.get() for k, v in self.v.items()},
        )
        self.crop.config(text=f"实际放大  {z:.1%}")
        if self.playing:
            self.request(True)
        self.draw()

    def export_timeline(self):
        if not self.path or self.busy:
            return
        self.stop()
        out = fd.asksaveasfilename(
            defaultextension=".mp4",
            initialfile=Path(self.path).stem + "_60fps.mp4",
            filetypes=[("MP4", "*.mp4")],
        )
        if not out:
            return
        import copy

        d = copy.deepcopy(self.cut)
        ms = self.ms if self.ms is not None else np.eye(3)[None, :2]
        size = self.size if self.ms is not None else [self.W, self.H]
        report = {}
        self.note("按时间轴导出 60 fps…")
        self.job(
            lambda p: retime.render(
                self.path,
                out,
                ms,
                size,
                d["start"],
                d["end"],
                d["speeds"],
                p,
                0 if d.get("full") else 1920,
                d.get("sound", True),
                d.get("neural", False),
                d.get("music", ""),
                report,
                method=d.get("method"),
            ),
            lambda result: mb.showinfo(
                "导出完成",
                f"{out}\n{result[0]} 帧 · {d.get('method')} · RIFE {report.get('backend', '')} {report.get('neural', 0)} 帧 {report.get('reason', '')}",
            ),
        )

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
                profile=self.profile.get(),
                points=self.points,
                box=self.box,
                settings={k: v.get() for k, v in self.v.items()},
                rows=None if self.rows is None else self.rows.tolist(),
                size=getattr(self, "size", None),
            )
            Path(path).write_text(json.dumps(data), encoding="utf8")
            self.saved[self.path] = path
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
            self.saved[self.path] = path
            if d.get("cut"):
                self.cut = d["cut"]
                self.cut.setdefault("start", 0)
                self.cut.setdefault("end", self.n / self.fps)
                self.cut.setdefault("speeds", [1.0] * 5)
            self.clock_update()
            self.choose(d["mode"])
            self.profile.set(d.get("profile", "自定义"))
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
            self.show(3 if self.H > self.W else 2)
            if self.cut["start"] > 0:
                self.request(False, 0)
            self.note("项目已打开  ·  空格播放，拖动曲线节点，点击波形设置高光")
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
        music = tk.StringVar(value=data.get("music", ""))
        hero = tk.StringVar(
            value=str(data.get("hero", round((data["start"] + data["end"]) / 2, 3)))
        )
        beats = []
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
            dt, src = retime.clock(a, b, speeds)
            for beat in beats[:240]:
                if beat > dt[-1]:
                    break
                bx = 52 + 668 * (np.interp(beat, dt, src) - a) / (b - a)
                graph.create_line(bx, 27, bx, 179, fill="#463d70", width=2)
            try:
                hx = 52 + 668 * (float(hero.get()) - a) / (b - a)
                if 52 <= hx <= 720:
                    graph.create_line(hx, 25, hx, 180, fill="#ffbe66", width=2)
            except ValueError:
                pass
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
        label(row, "MiMo", bold=True)
        visual = tk.BooleanVar(value=False)
        tk.Checkbutton(
            row,
            text="发送 9 张缩略图",
            variable=visual,
            bg=PANEL,
            fg=FG,
            selectcolor=ACC,
            activebackground=PANEL,
            activeforeground=FG,
        ).pack(side="left")
        key = field("Key", "", 14, True)
        goal = field("要求", "突出商品细节", 15)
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
        self.editor_status = message

        def toggle_vision(*args):
            message.config(
                text="视觉剪辑将向小米发送最多 9 张长边 512 像素的抽帧、时间码、鼓点及要求。不会上传音频或完整视频。"
                if visual.get()
                else "仅发送运动统计和文字要求。密钥不保存。"
            )

        visual.trace_add("write", toggle_vision)

        def ask():
            if self.busy:
                return
            token = key.get().strip()
            task = goal.get()
            if not token:
                message.config(text="请填写 MiMo API Key")
                return

            use_visual = visual.get()
            current_beats = list(beats)

            def done(d):
                if not w.winfo_exists():
                    return
                start.set(d["start"])
                end.set(d["end"])
                preset(d["speeds"])
                hero.set(str(d.get("hero", round((d["start"] + d["end"]) / 2, 3))))
                message.config(text=d["reason"])
                if music.get():
                    snap()

            key.set("")
            message.config(text="MiMo 正在分析运动轨迹…")
            self.job(
                lambda p: (
                    vision.plan(self.path, token, task, current_beats)
                    if use_visual
                    else mimo.recommend(self.adjusted, self.fps, token, task)
                ),
                done,
            )

        btn(row, "生成建议", ask, "right", ACC)
        row = frame(w)
        label(row, "高光 / 秒", size=9)
        tk.Entry(
            row,
            width=7,
            textvariable=hero,
            bg=BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
        ).pack(side="left")
        hero.trace_add("write", draw)

        def snap():
            if self.busy:
                return
            try:
                a, b = values()
                h = float(hero.get())
                if not a < h < b:
                    raise ValueError("高光时刻须在入点和出点之间")
            except ValueError as ex:
                message.config(text=str(ex))
                return
            path = music.get() or rhythm.DEMO
            music.set(path)

            def finish(v):
                if not w.winfo_exists():
                    return
                beats[:] = list(v)
                controls, actual, target = rhythm.align(a, b, h, speeds, v)
                preset(controls)
                status.config(
                    text=f"高光 {actual[0]:.2f}s · 偏差 {abs(target[0] - actual[0]) * 1000:.0f}ms"
                )

            if path == rhythm.DEMO:
                finish(rhythm.detect(path, 2 * (b - a) + 1))
            else:
                self.job(lambda _: rhythm.detect(path, 2 * (b - a) + 1), finish)

        def choose_music():
            selected = fd.askopenfilename(
                parent=w, filetypes=[("音乐", "*.wav *.mp3 *.m4a *.flac *.aac")]
            )
            if selected:
                music.set(selected)
                snap()

        def clear_music():
            music.set("")
            beats.clear()
            status.config(text="")
            draw()

        btn(row, "内置 120 BPM", lambda: (music.set(rhythm.DEMO), snap()))
        btn(row, "选择配乐", choose_music)
        btn(row, "对齐鼓点", snap)
        btn(row, "取消配乐", clear_music)
        status = label(row, "", "right", GREEN, 9)
        row = frame(w)
        caption = label(row, "", size=9, color=DIM)

        def describe(*_):
            caption.config(
                text=(
                    "配乐替换原声 · " + Path(music.get()).name[:36]
                    if music.get()
                    else "未使用配乐"
                )
                + "     紫线 = 鼓点   橙线 = 高光    ·    先选择配乐，再生成建议即可自动卡点"
            )

        music.trace_add("write", describe)
        describe()
        if music.get() == rhythm.DEMO:
            beats[:] = list(rhythm.detect(rhythm.DEMO, 2 * dur + 1))
            draw()
        row = frame(w)
        neural = tk.BooleanVar(value=data.get("neural", False))
        sound = tk.BooleanVar(value=data.get("sound", True))
        full = tk.BooleanVar(value=data.get("full", False))
        for title, v in [
            ("RIFE 神经补帧", neural),
            ("原声（随速变调）", sound),
            ("原分辨率", full),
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
            try:
                highlight = float(hero.get())
                if not np.isfinite(highlight):
                    raise ValueError
            except ValueError:
                message.config(text="请填写有效高光时间")
                return
            self.cut = dict(
                music=music.get(),
                neural=neural.get(),
                hero=highlight,
                start=a,
                end=b,
                speeds=speeds.copy(),
                sound=sound.get(),
                full=full.get(),
                reason=message.cget("text"),
            )
            self.cut["method"] = "RIFE" if neural.get() else "光流"
            self.retime_now()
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
                use_rife = neural.get()
                soundtrack = music.get()
                report = {}
                self.note(
                    "正在导出 · 首次 RIFE 推理需下载 10.6 MB 权重"
                    if use_rife
                    else "正在导出…"
                )
                self.job(
                    lambda p: retime.render(
                        self.path,
                        out,
                        ms,
                        self.size,
                        a,
                        b,
                        speeds,
                        p,
                        limit,
                        audio,
                        use_rife,
                        soundtrack,
                        report,
                    ),
                    lambda stats: mb.showinfo(
                        "60 fps 导出完成",
                        f"{out}\\n共 {stats[0]} 帧，插帧请求 {stats[1]} 帧，RIFE 合成 {report.get('neural', 0)} 帧。{report.get('reason', '')}",
                    ),
                )
            else:
                self.note("曲线已更新，空格预览或点击导出视频")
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
    if sys.argv[1:] == ["--check-rife"]:
        import neural

        def verify():
            img = np.zeros((96, 160, 3), np.uint8)
            img[20:60, 30:80] = 255
            flow = neural.Neural(160, 96, retime.Optical(160, 96))
            try:
                for i in range(4):
                    flow.mix(img, np.roll(img, 8, axis=1), 0.5, i)
                backend, completed = flow.backend, flow.count
                if flow.proc:
                    flow.pipe.send(None)
                    flow.proc.join(5)
                    flow.mix(img, np.roll(img, 8, axis=1), 0.5, 5)
                return f"RIFE {completed}/4; backend {backend}; fallback {flow.backend}"
            finally:
                flow.close()

        neural.ROOT.mkdir(exist_ok=True, parents=True)
        (neural.ROOT / "check-rife.txt").write_text(verify(), encoding="utf8")
        sys.exit(0)
    root = tk.Tk()
    app = App(root)
    root.update_idletasks()
    for path in sys.argv[1:]:
        if path.lower().endswith(".aps"):
            app.open_project(path)
        else:
            app.load(path)
    root.mainloop()
