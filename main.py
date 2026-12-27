import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
import projects
import delivery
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

import batch
import engine as e
import mimo
import retime
import rhythm
import vault
import vision
from engine import cv, np
from providers import LIMITS, SERVICES, complete, suggest, validate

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


import desktop as ui
from presets import PROFILES
from stabilize import recommend
from studio import Studio


class App(Studio):
    def __init__(self, r):
        self.r = r
        self.retiring = []
        self.lan_host = self.lan_window = None
        r.title("AI Point Stabilizer  ·  Windows 0.11.3")
        r.configure(bg=ui.BG)
        r.minsize(1080, 655)
        r.geometry(
            f"{min(1550, r.winfo_screenwidth() - 28)}x{min(945, r.winfo_screenheight() - 80)}"
        )
        if os.name == "nt":
            # Keep native window controls, snapping and resizing.
            import ctypes

            try:
                hwnd = ctypes.windll.user32.GetParent(r.winfo_id())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4
                )
            except (OSError, AttributeError):
                pass
        r.option_add("*Font", "{Microsoft YaHei UI} 10")
        self.cut = None
        self.path = None
        self.paths = []
        self.clips = {}
        self.failures = {}
        self.batch_title = ""
        self.span = self.used = None
        self.quality = tk.IntVar(value=800)
        self.rows = None
        self.mode = 0
        self.view = 2

        self.split = 0.5
        self.busy = self.playing = False
        self.jobs = queue.Queue()
        self.saved = {}
        self.anchor = 0
        self.i = 0
        self.points = []
        self.box = None
        self.subject = ""
        self.keys = {}
        self.drag = None
        self.frames = []
        self.ms = None
        self.mark = tk.PhotoImage(file=str(Path(__file__).parent / "mark.png"))
        r.iconphoto(True, self.mark)
        menus = [
            (
                "文件",
                [
                    ("导入视频", self.load),
                    ("打开项目", self.open_project),
                    ("保存当前素材  ·  .aipoint", self.save),
                    ("保存整批工程  ·  Ctrl+S", lambda: batch.save_project(self)),
                    ("导出成片、音频或剪辑工程", self.deliver),
                    ("快速导出 MP4", self.export_timeline),
                    (
                        "仅剪辑导出（无防抖）",
                        lambda: self.deliver(edit_only=True),
                    ),
                    ("批量稳定", self.batch),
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
            (
                "设置",
                [
                    ("局域网与 MCP", self.lan),
                    ("模型服务", self.api),
                    ("预览声音", self.toggle_audio),
                ],
            ),
        ]
        ui.toolbar(self, r, menus)
        self.timeline_init(r)
        main = tk.Frame(r, bg=ui.BG)
        main.pack(fill="both", expand=True, padx=10)
        ui.sidebar(self, main)
        ui.inspector(self, main, PROFILES, LIMITS)
        ui.monitor(self, main)
        self.can.bind("<Configure>", lambda _: self.draw())
        self.can.bind("<Shift-Button-1>", self.correct)
        self.can.bind("<Button-1>", self.press)
        self.can.bind("<B1-Motion>", self.move)
        self.can.bind("<ButtonRelease-1>", self.release)
        self.can.bind("<Button-3>", lambda _: self.undo())
        r.bind("<Control-s>", lambda _: batch.save_project(self))
        r.bind("<space>", lambda _: self.toggle())
        r.bind("<Left>", lambda _: self.goto(self.i - 1))
        r.bind("<Right>", lambda _: self.goto(self.i + 1))
        r.protocol("WM_DELETE_WINDOW", self.close)
        self.last_error = ""
        r.report_callback_exception = self.ui_error
        self.quality.trace_add("write", self.proxy_changed)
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

    def lan(self, auto=False):
        import lanpanel

        lanpanel.open_panel(self, auto)

    def close(self):
        if self.lan_host and not self.lan_host.done.is_set():
            self.lan_host.stop()
            self.note("正在关闭局域网服务并清理临时文件")
            self.r.after(200, self.close)
            return
        if self.busy:
            self.cancel = True
            self.note("正在停止任务，请稍后关闭")
            return
        if self.path:
            self.cap.release()
        self.stop()
        if self.media:
            self.media.close()
            self.retiring.append(self.media)
            self.media = None
        if any(x.worker.is_alive() for x in self.retiring):
            self.note("正在释放预览进程…")
            self.r.withdraw()
            self.r.after(100, self.close)
            return
        # The Tcl interpreter may still process pending events after destroy.
        # Remove the recurring poll and preview callbacks before their commands.
        self.r.after_cancel(self.poll_timer)
        self.r.after_cancel(self.pump_timer)
        self.r.destroy()

    def note(self, s):
        self.status.config(text=s)

    def job(self, work, done):
        if self.busy:
            return
        self.busy = True
        self.cancel = False
        self.stop()
        self.start.set(caption="取消任务", style="cancel")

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
                self.jobs.put((done, res))
            except Exception as exc:
                self.jobs.put(("error", str(exc)))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        self.poll_timer = self.r.after(75, self.poll)
        while not self.jobs.empty():
            fn, x = self.jobs.get()
            if fn == "clip_result":
                batch.finished(self, x)
                continue
            if fn == "batch_title":
                self.batch_title = x
                continue
            if fn == "p":
                self.note(f"{self.batch_title}  处理中  {min(x, 1):.1%}")
                continue
            self.busy = False
            self.batch_title = ""
            self.start.set(caption="开始分析", style="primary")
            if fn == "error":
                self.note(x if "取消" in x else "已停止")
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

    def batch(self):
        batch.panel(self)

    def deliver(self, edit_only=False):
        if self.busy:
            return
        if not self.path:
            self.load()
            return
        batch.remember(self)
        delivery.dialog(self, [self.clips[self.path]], edit_only=edit_only)

    def load(self, path=None, restore=True):
        if self.busy:
            return
        if not path:
            files = fd.askopenfilenames(
                filetypes=[
                    ("视频", "*.mp4 *.mkv *.mov *.avi *.webm"),
                    ("所有文件", "*"),
                ]
            )
            if len(files) > 1:
                batch.import_many(self, files)
                return
            path = files[0] if files else None
        if not path:
            return
        batch.remember(self)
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
        self.span = self.used = None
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
        if restore and path in self.clips:
            d = self.clips[path]
            if d["n"] == self.n and abs(d["fps"] - self.fps) < 0.001:
                batch.restore(self, d)
                return True
        self.show(3 if self.H > self.W else 2)
        self.note("拖动时间轴，在任意帧选点或框选，自动双向跟踪")

        return True

    def overlay(self):
        self.hud = not self.hud
        self.hudbtn.set(active=self.hud)
        self.draw()

    def suggestion(self):
        if self.rows is None or batch.issue(batch.state(self)):
            return None, "请先分析当前片段和代理画质"
        lo, hi = self.active_span()
        return recommend(
            self.adjusted[lo:hi], self.size, self.fps, product=self.mode == 4
        )

    def apply_suggestion(self):
        if self.busy:
            return
        if self.rows is None or batch.issue(batch.state(self)):
            self.analyze(after=self.apply_suggestion)
            return
        name, reason = self.suggestion()
        if name:
            self.use_profile(name)
        self.note((name + "  ·  " if name else "") + reason)

    def use_profile(self, name):
        if self.busy:
            return
        product = name in ("商品环绕", "盒装防抖")
        if (product and self.mode != 4) or (
            self.mode == 4 and name in ("低裁切", "定机位")
        ):
            if self.choose(4 if product else (3 if self.box else 0)) is False:
                return
        self.profile.set(name)
        for k, v in zip(
            ("strength", "smooth", "keep", "zoom", "lock", "rotate", "scale", "crop"),
            (*PROFILES[name], True),
        ):
            self.v[k].set(v)
            if k in self.labels:
                self.labels[k].config(text=f"{v}%")
        if self.mode:
            self.v["lock"].set(True)
        if self.mode == 3 and name == "手持轻稳":
            self.v["scale"].set(True)
        if self.rows is not None:
            self.update()
        elif product and not self.box:
            self.note("在任意帧框选商品主体。玻璃瓶可框整瓶或清晰瓶盖。")
        else:
            self.note("已应用 " + name + "  ·  点击开始分析")

    def choose(self, i):
        if self.busy:
            return
        self.ensure_kept()
        if self.mode == i:
            self.show(0)
            self.note("已保留目标，可在当前帧重新选取")
            return
        reuse = bool(self.box) and self.mode in (3, 4) and i in (3, 4)
        discard = not reuse and (self.box or self.points)
        if self.rows is not None or discard:
            msg = (
                "将保留选框和参考帧，重置轨迹和手动修正。"
                if reuse
                else "切换会清除当前目标、轨迹和修正。"
            )
            if not mb.askyesno("切换跟踪", msg + "继续吗？", parent=self.r):
                return False
        self.mode = i
        preset = self.profile.get()
        guided = preset in ("云台步行", "急抖修复", "推拉防抖")
        self.profile.set("商品环绕" if i == 4 else preset if guided else "自定义")
        for j, b in enumerate(self.modes):
            b.set(active=i == j)
        self.show(0)
        self.v["lock"].set(i > 0)
        if i in (1, 2, 3):
            self.v["scale"].set(preset != "急抖修复")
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
        if reuse:
            self.drag = None
            self.invalidate()
            self.note("已保留选框和参考帧，请重新分析")
        else:
            self.clear()

    def clear(self):
        if self.busy:
            return
        self.points = []
        self.box = None
        self.subject = ""
        self.anchor = self.i
        self.drag = None
        self.invalidate()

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
        self.subject = ""
        self.invalidate()

    def invalidate(self):
        self.live = None
        self.keys = {}
        self.rows = self.ms = None
        self.span = self.used = None
        if self.path:
            self.failures.pop(self.path, None)
        self.tracking_info.config(text="")
        self.crop.config(text="")
        self.track_crop.config(text="")
        self.conf.config(text="")
        s = "\n".join(
            f"●  {i + 1:02}      {x:.1%}   {y:.1%}"
            for i, (x, y) in enumerate(self.points)
        )
        self.tracklist.config(
            text=s
            or (
                ("●   " + (self.subject or "区域锁定"))
                if self.box
                else [
                    "自动检测画面特征",
                    "在当前帧选点",
                    "点击添加跟踪点",
                    "拖动选择目标",
                    "框选商品或彩色标志",
                ][self.mode]
            )
        )
        self.draw()
        self.drawtime()
        self.refresh_library()

    def show(self, i):
        self.view = i
        for j, b in enumerate(self.tabs):
            b.set(active=i == j)
        self.draw()

    def xy(self, event):
        x, y, w, h = self.bounds
        return np.clip([(event.x - x) / w, (event.y - y) / h], 0, 0.9999).tolist()

    def active_span(self):
        lo, hi = e.interval(self.cut, self.n, self.fps)
        start, end = self.span or (0, len(self.rows))
        return max(lo, start), min(hi, end, len(self.rows))

    def correct(self, event):
        if (
            self.busy
            or self.rows is None
            or not self.mode
            or self.view != 0
            or self.i == self.anchor
        ):
            self.note("分析后在原始视图 Shift+点击修正主体中心（参考帧除外）")
            return
        self.stop()
        x, y, w, h = self.bounds
        if not (x <= event.x < x + w and y <= event.y < y + h):
            self.note("请点击视频画面内的主体")
            return
        lo, hi = self.active_span()
        if not (lo <= self.i < hi and lo <= self.anchor < hi):
            self.note("请在已分析的保留段内修正，并保留参考帧")
            return
        self.keys[self.i] = self.xy(event)
        self.update()
        self.drawtime()
        self.note("已修正当前位置，右键删除当前修正")

    def press(self, event):
        if not self.path or self.busy:
            return
        self.stop()
        if not self.ensure_kept():
            return
        if self.view == 2 and self.rows is not None:
            self.drag = "split"
            self.move(event)
            return
        self.drag = None
        if self.view == 1 or (self.view == 3 and self.rows is not None):
            self.show(0)
            self.note("已切换原始视图，请在当前帧重新选取")
            return
        x, y, w, h = self.bounds
        if not (x <= event.x < x + w and y <= event.y < y + h):
            return
        self.drag_frame = self.i
        p = self.xy(event)
        if self.mode in (3, 4):
            self.drag = p
        elif self.mode:
            if not self.replace_target():
                return
            self.points = (
                [p] if self.mode == 1 or self.anchor != self.i else self.points + [p]
            )
            self.anchor = self.i
            self.invalidate()

    def weak_frame(self):
        if self.busy:
            return
        if self.rows is None:
            self.note("分析后，可定位到跟踪不稳的片段")
            return
        lo, hi = self.active_span()
        if lo >= hi:
            self.note("保留段尚未分析")
            return
        bad = self.adjusted[lo:hi, 4] < 0.35
        starts = np.flatnonzero(bad & ~np.r_[False, bad[:-1]]) + lo
        if not len(starts):
            self.note("当前片段未检测到低置信度帧")
            return
        i = int(starts[np.searchsorted(starts, self.i, side="right") % len(starts)])
        self.goto(i, exact=True)
        self.show(0)
        self.note(f"共 {len(starts)} 段跟踪较弱 · 第 {i + 1} 帧 · Shift + 单击修正中心")

    def subjects(self):
        if not self.path or self.busy:
            self.note("先导入素材，再识别主体")
            return
        self.stop()
        if not self.ensure_kept():
            return
        self.goto(self.i, exact=True)
        from subjects import candidates

        choices = candidates(self.f)
        dialog = ui.popup(self.r)
        dialog.title("选择跟踪主体")
        dialog.transient(self.r)
        dialog.configure(bg=ui.PANEL, padx=18, pady=14)
        dialog.resizable(False, False)
        dialog.photos = []

        def release_photos(event):
            if event.widget is dialog:
                dialog.photos.clear()

        dialog.bind("<Destroy>", release_photos, add=True)
        at = self.i
        tk.Label(
            dialog,
            text=f"主体候选    ·    第 {at + 1} 帧",
            font=ui.face(16, True),
            fg=ui.FG,
            bg=ui.PANEL,
        ).pack(anchor="w", pady=6)
        tk.Label(
            dialog,
            text="点击预览图选择目标，再开始分析"
            if choices
            else "没有可靠候选，请手动框选",
            font=ui.face(12),
            fg=ui.DIM,
            bg=ui.PANEL,
        ).pack(anchor="w")

        def pick(name, box):
            if not name.strip():
                return
            dialog.destroy()
            if self.i != at:
                return
            if self.mode not in (3, 4):
                if self.choose(4 if "包装" in name or "瓶盖" in name else 3) is False:
                    return
            elif box and not self.replace_target():
                return
            self.show(0)
            self.subject = name.strip()[:18]
            if box:
                self.anchor = at
                self.box = box
                self.invalidate()
                self.note(self.subject + " · 可重新拖框微调，或直接分析")
            else:
                self.note("在画面中拖框选择「" + self.subject + "」")

        h, w = self.f.shape[:2]
        for item in choices:
            x, y, b, d = np.rint(np.array(item["box"]) * [w, h, w, h]).astype(int)
            patch = self.f[y : y + d, x : x + b]
            scale = min(92 / patch.shape[1], 58 / patch.shape[0])
            thumb = cv.resize(
                patch, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA
            )
            photo = tk.PhotoImage(
                master=dialog,
                data=cv.imencode(".ppm", thumb)[1].tobytes(),
                format="PPM",
            )
            dialog.photos.append(photo)
            tk.Button(
                dialog,
                image=photo,
                compound="left",
                text="     " + item["name"],
                anchor="w",
                height=61,
                command=lambda item=item: pick(**item),
                relief="flat",
                bd=0,
                bg=ui.GRAY,
                fg=ui.FG,
                activebackground=ui.TINT,
                activeforeground=ui.BLUE,
                cursor="hand2",
            ).pack(fill="x", pady=3)
        field = tk.Entry(
            dialog,
            relief="flat",
            bg=ui.GRAY,
            fg=ui.FG,
            insertbackground=ui.FG,
            width=28,
        )
        field.pack(fill="x", ipady=7, pady=(12, 5))
        field.insert(0, self.subject or "我的主体")
        field.selection_range(0, "end")
        tk.Button(
            dialog,
            text="自定义名称并手动框选",
            command=lambda: pick(field.get(), None),
            bg=ui.ACC,
            fg="white",
            relief="flat",
            pady=6,
        ).pack(fill="x")
        dialog.update_idletasks()
        dialog.geometry(
            f"+{self.r.winfo_rootx() + max(0, (self.r.winfo_width() - dialog.winfo_width()) // 2)}+{self.r.winfo_rooty() + max(0, (self.r.winfo_height() - dialog.winfo_height()) // 2)}"
        )
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def replace_target(self):
        replacing = self.rows is not None or (
            self.mode == 2 and self.points and self.anchor != self.i
        )
        return not replacing or mb.askyesno(
            "重新选取",
            "重新选取将清除已有轨迹和修正。保留轨迹请用 Shift + 单击修正。继续吗？",
            parent=self.r,
        )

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
            x + w * self.xy(event)[0],
            y + h * self.xy(event)[1],
            outline=GREEN,
            width=2,
            tags="box",
        )

    def release(self, event):
        if isinstance(self.drag, list):
            p = np.array(self.xy(event))
            rect = [*np.minimum(p, self.drag), *abs(p - self.drag)]
            ratio = min(1, self.quality.get() / max(self.W, self.H))
            if (
                self.i != self.drag_frame
                or min(rect[2] * self.W, rect[3] * self.H) * ratio < 11
            ):
                self.note("请在同一帧拖出更大的选框，原有选择已保留")
                self.draw()
            elif self.replace_target():
                self.box = rect
                self.subject = self.subject or "手动框选"
                self.anchor = self.i
                self.invalidate()
                self.note(
                    "已框选 · 点击左侧保存并下一条"
                    if getattr(self, "box_queue", [])
                    else f"参考帧 {self.i} · 点击开始分析，向前和向后跟踪"
                )
            else:
                self.draw()
        self.drag = None

    def draw(self):
        c = self.can
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        if not self.path:
            ui.empty_stage(self, W, H)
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
            lo, hi = self.active_span()
            score = self.adjusted[idx, 4]
            if not lo <= idx < hi:
                self.conf.config(
                    text="片段外" if not self.kept(idx) else "未分析", fg=ui.GOLD
                )
            elif idx in self.active_keys:
                self.conf.config(
                    text=f"已修正 · 原始 {self.rows[idx, 4]:.0%}", fg=ui.GREEN
                )
            else:
                self.conf.config(
                    text=f"质量  {score:.0%}",
                    fg=ui.GREEN if score >= 0.35 else "#ff9169",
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
                ui.rounded(c, xx + 8, y + 8, 67, 25, 12, ui.INK)
                c.create_text(xx + 41, y + 20, text=txt, fill=ui.BLUE if i else ui.FG)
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
                ui.rounded(c, pos - 30, y + 8, 60, 25, 12, ui.INK)
                c.create_text(pos, y + 20, text=s, fill=ui.FG)
        if self.hud and self.i == self.anchor and (self.view == 0 or self.ms is None):
            for a, b in self.points:
                self.cross(x + w * a, y + h * b)
            if self.box:
                a, b, d, g = self.box
                c.create_rectangle(
                    x + w * a,
                    y + h * b,
                    x + w * (a + d),
                    y + h * (b + g),
                    outline=ui.GOLD,
                    width=2,
                )
        if self.hud and self.rows is not None and self.mode != 0 and lo <= idx < hi:
            span = slice(max(lo, idx - 30), idx + 1)
            trail = e.trail_points(
                self.adjusted[span, :2], self.ms[span] if self.view else None
            )
            trail = trail / self.size * [w, h] + [x, y]
            if len(trail) > 1:
                c.create_line(*trail.flatten(), fill=ui.GOLD, width=2)
            self.cross(*trail[-1])
            if self.box:
                cx, cy = trail[-1]
                z = np.linalg.norm(self.ms[idx, 0, :2]) if self.view else 1
                sx, sy = self.rows[idx, 5:7] if self.rows.shape[1] >= 7 else (1, 1)
                dx, dy = self.box[2] * w * z * sx / 2, self.box[3] * h * z * sy / 2
                color = ui.GOLD if self.adjusted[idx, 4] >= 0.35 else "#ff6f51"
                dx, dy = min(w / 2, dx), min(h / 2, dy)
                for a in (-1, 1):
                    for b in (-1, 1):
                        X, Y = (
                            np.clip(cx + a * dx, x, x + w),
                            np.clip(cy + b * dy, y, y + h),
                        )
                        c.create_line(
                            X - a * 14, Y, X, Y, X, Y - b * 14, width=3, fill=color
                        )
        from studio import stamp

        self.tc.config(text=stamp(self.render_at) + " / " + stamp(self.dst[-1]))

    def cross(self, x, y):
        c = self.can
        c.create_oval(x - 9, y - 9, x + 9, y + 9, outline=ui.GOLD, width=2)
        c.create_line(x - 6, y, x + 6, y, fill="white", width=2)
        c.create_line(x, y - 6, x, y + 6, fill="white", width=2)

    def kept(self, i):
        lo, hi = e.interval(self.cut, self.n, self.fps)
        return lo <= i < hi

    def analyze(self, after=None):
        if self.busy:
            self.cancel = True
            return
        if not self.path:
            self.load()
            return
        problem = batch.problem(batch.state(self))
        if problem:
            self.guide_target(problem)
            return
        span = e.interval(self.cut, self.n, self.fps)
        width = self.quality.get()
        self.note("正在跟踪…")

        def done(res):
            self.failures.pop(self.path, None)
            self.rows, self.size = res
            self.span, self.used = span, width
            self.keys = batch.valid_keys(self.keys, self.anchor, *span)
            self.update()
            self.show(3 if self.H > self.W else 2)
            self.drawtime()
            self.refresh_library()
            if not self.covered(self.cut):
                return
            if after:
                after()
                return
            name, reason = self.suggestion()
            weak = sum(self.adjusted[span[0] : span[1], 4] < 0.35)
            tip = f"推荐「{name}」" if name else "请检查跟踪"
            self.note(f"低质量 {weak} 帧  ·  {tip}  ·  {reason}")

        self.job(
            lambda p: e.track(
                self.path,
                self.points,
                self.box,
                p,
                product=self.mode == 4,
                anchor=self.anchor,
                width=width,
                span=span,
                cached=self.media.frames,
            ),
            done,
        )

    def update(self):
        self.lock_indicator()
        if self.rows is None:
            return
        self.live = None
        lo, hi = self.active_span()
        self.active_keys = batch.valid_keys(self.keys, self.anchor, lo, hi)
        self.adjusted = batch.adjust(
            self.rows, self.size, self.active_keys, self.anchor, lo, hi
        )
        self.tracking_info.config(
            text=(
                f"{hi - lo:,} 帧  ·  质量 {np.mean(self.adjusted[lo:hi, 4]):.1%}  ·  修正 {len(self.active_keys)} 帧"
                if hi > lo
                else "保留段尚未分析"
            )
        )
        self.ms, z = e.transforms(
            self.adjusted,
            self.size,
            self.fps,
            product=self.mode == 4,
            profile=self.profile.get(),
            anchor=self.anchor,
            span=self.span,
            **{k: v.get() for k, v in self.v.items()},
        )
        if self.v["crop"].get():
            color = ui.GOLD if z >= 1.25 else ui.GREEN
            self.track_crop.config(text=f"基础放大 {z:.1%}", fg=color)
            self.crop.config(
                text=f"基础放大 {z:.1%}  ·  视野宽度约 {1 / z:.0%}", fg=color
            )
        else:
            self.track_crop.config(text="自动裁切已关", fg=ui.DIM)
            self.crop.config(text="自动裁切已关  ·  边缘可能拉伸", fg=ui.DIM)
        if self.playing:
            self.request(True)
        self.draw()

    def proxy_changed(self, *_):
        if self.path and self.cut:
            self.refresh_library()
            if self.rows is not None and self.quality.get() != self.used:
                self.note("代理尺寸已改变，请重新分析或切回原画质")

    def covered(self, cut):
        reason = batch.issue(batch.state(self, cut))
        if reason or self.ms is None:
            self.note((reason or "未分析") + "，请检查目标并重新分析")
            return False
        return True

    def guide_target(self, reason):
        self.seek_in()
        self.show(0)
        self.note(
            {
                "目标在片段外": "原参考帧已裁掉，请在保留段内重新选取",
                "待选目标": "请在保留段内选择跟踪目标",
                "片段太短": "保留片段至少需要两帧",
            }.get(reason, reason)
        )

    def export_timeline(self, edit_only=False):
        if not self.path or self.busy:
            return
        self.stop()
        d = batch.state(self)
        lo, hi = batch.bounds(d)
        problem = batch.problem(d)
        if hi - lo < 2 or (problem and not edit_only):
            self.guide_target(problem)
            return
        label = f"{batch.MODES[self.mode]} · 第 {lo + 1}–{hi} 帧 · {batch.QUALITY[d['width']]}"
        if not edit_only:
            reason = batch.issue(d)
            if reason or self.ms is None:
                message = (
                    label + "\n" + (reason or "待分析") + "，按当前设置分析并导出？"
                )
                if (
                    reason == "代理尺寸已改变"
                    and self.used in batch.QUALITY
                    and self.ms is not None
                ):
                    answer = mb.askyesnocancel(
                        "分析并导出",
                        message
                        + f"\n选“否”切回 {batch.QUALITY[self.used]} 并沿用已有分析。",
                        parent=self.r,
                    )
                    if answer is None:
                        return
                    if not answer:
                        self.quality.set(self.used)
                        return self.export_timeline()
                elif not mb.askyesno("分析并导出", message, parent=self.r):
                    return
                self.analyze(after=self.export_timeline)
                return
        else:
            label = "仅剪辑 · 无防抖"
        out = fd.asksaveasfilename(
            defaultextension=".mp4",
            title="导出 60 fps · " + label,
            initialfile=Path(self.path).stem + "_60fps.mp4",
            filetypes=[("MP4", "*.mp4")],
        )
        if not out:
            return
        import copy

        if not edit_only and not self.covered(self.cut):
            return
        d = retime.effective(copy.deepcopy(self.cut))
        ms = np.eye(3)[None, :2] if edit_only else self.ms
        size = [self.W, self.H] if edit_only else self.size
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
                f"{out}\n{label}\n{result[0]} 帧 · {d.get('method')} · RIFE {report.get('backend', '')} {report.get('neural', 0)} 帧 {report.get('reason', '')}",
            ),
        )

    def render(self):
        if self.busy:
            return
        if self.ms is None:
            self.note("请先完成分析")
            return
        if batch.bounds(batch.state(self)) != (0, self.n):
            self.note("已裁剪片段，请使用时间轴导出")
            return
        if not self.covered(self.cut):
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
            defaultextension=projects.EXT,
            title="保存当前素材 · 限本机当前 Windows 账户",
            filetypes=[("AI Point 工程", "*.aipoint")],
        )
        if path:
            data = dict(
                n=self.n,
                fps=self.fps,
                cut=self.cut,
                keys=self.keys,
                anchor=self.anchor,
                span=self.span,
                quality=self.quality.get(),
                used=self.used,
                path=self.path,
                mode=self.mode,
                profile=self.profile.get(),
                points=self.points,
                box=self.box,
                subject=self.subject,
                settings={k: v.get() for k, v in self.v.items()},
                rows=None if self.rows is None else self.rows.tolist(),
                size=getattr(self, "size", None),
            )
            try:
                projects.write(path, data)
            except Exception as ex:
                mb.showerror("无法保存工程", str(ex), parent=self.r)
                return
            self.saved[self.path] = path
            self.note("工程已保存 · 仅本机当前 Windows 账户可打开，请保留原片及配乐")

    def open_project(self, path=None):
        if self.busy:
            return
        path = path or fd.askopenfilename(
            filetypes=[("AI Point 工程", "*.aipoint *.aps *.apsbatch")]
        )
        if not path:
            return
        try:
            d = projects.read(path)
            batch.end_guide(self)
            if "clips" in d:
                return batch.open_project(self, d)
            if not Path(d["path"]).is_file():
                raise ValueError("原视频不存在")
            if "n" in d:
                n, fps, _, _ = e.probe(d["path"])
                if n != d["n"] or abs(fps - d["fps"]) >= 0.001:
                    raise ValueError("原视频已更换，请重新导入")
            if not self.load(d["path"], restore=False):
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
            self.anchor = max(0, min(self.n - 1, int(d.get("anchor", 0))))
            self.quality.set(d.get("quality", 800))
            self.points = d["points"]
            self.box = d["box"]
            self.subject = str(d.get("subject", ""))[:18]
            self.invalidate()
            for k, v in d["settings"].items():
                self.v[k].set(v)
                self.labels[k].config(text=str(v) + "%") if k in self.labels else None
            if d["rows"]:
                if len(d["rows"]) != self.n:
                    raise ValueError("素材帧数已改变，请重新分析")
                self.keys = {int(k): v for k, v in d.get("keys", {}).items()}
                self.rows = np.array(d["rows"])
                self.span = d.get("span")
                self.keys = batch.valid_keys(
                    self.keys, self.anchor, *(self.span or (0, self.n))
                )
                self.used = d.get("used", 800)
                self.size = d["size"]
                self.update()
                self.drawtime()
            self.show(3 if self.H > self.W else 2)
            if self.cut["start"] > 0:
                self.seek_in()
            self.refresh_library()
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
        w = ui.popup(self.r)
        w.title("轻剪辑   /   60 fps")
        w.transient(self.r)
        w.grab_set()
        w.configure(bg=PANEL, padx=14, pady=10)
        dur = self.n / self.fps
        data = self.cut or dict(start=0, end=dur, speeds=[1.0] * 5, reason="")
        speeds = data["speeds"].copy()
        before_beat = list(data.get("pre_beat", []))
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

        # Keep frame timestamps exact while displaying short decimal seconds.
        # Rounding 1/24 to 0.0417 would move a half-open range by one frame.
        originals = {}

        def set_time(var, seconds):
            text = str(round(seconds, 4))
            originals[str(var)] = (text, seconds)
            var.set(text)

        def read_time(var):
            text, seconds = originals[str(var)]
            return seconds if var.get() == text else float(var.get())

        start = field("入点 / 秒", "")
        set_time(start, data["start"])
        btn(row, "用当前帧", lambda: set_time(start, self.i / self.fps))
        end = field("出点 / 秒", "")
        set_time(end, data["end"])
        btn(row, "用当前帧", lambda: set_time(end, (self.i + 1) / self.fps))
        btn(row, "全片", lambda: (set_time(start, 0), set_time(end, dur)))
        graph = tk.Canvas(w, width=760, height=218, bg=BG, highlightthickness=0)
        graph.pack(fill="x", pady=6)

        def values():
            a = read_time(start)
            b = read_time(end)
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
            before_beat.clear()
            speeds[i] = round(max(0.5, min(2, (222 - event.y) / 98)), 2)
            draw()

        graph.bind("<Button-1>", drag)
        graph.bind("<B1-Motion>", drag)
        for v in (start, end):
            v.trace_add("write", draw)
        draw()
        row = frame(w)

        def preset(v):
            before_beat.clear()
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
        service, endpoint, model, saved = self.provider()
        label(row, service + " · " + model, bold=True)
        visual = tk.BooleanVar(value=False)
        tk.Checkbutton(
            row,
            text="发送保留段缩略图",
            variable=visual,
            bg=PANEL,
            fg=FG,
            selectcolor=ACC,
            activebackground=PANEL,
            activeforeground=FG,
        ).pack(side="left")
        key = field("Key", saved, 14, True)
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
            or "仅发送保留段的运动统计和要求。请核对上方服务商。临时填写的 Key 不会保存。",
        )
        message.pack(fill="x")
        self.editor_status = message

        def toggle_vision(*args):
            message.config(
                text="视觉剪辑只从当前入点至出点抽取最多 9 张长边 512 像素的画面，向所选模型发送缩略图、时间码、鼓点及要求。不会上传音频或完整视频。"
                if visual.get()
                else "仅发送保留段的运动统计和文字要求。"
            )

        visual.trace_add("write", toggle_vision)

        def ask():
            if self.busy:
                return
            token = key.get().strip()
            task = goal.get()
            if not token and endpoint.startswith("https://"):
                message.config(text="请填写 API Key 或在模型服务中保存配置")
                return

            use_visual = visual.get()
            try:
                bounds = values()
                if not use_visual and self.span:
                    # Tracking uses nearest-frame boundaries. The advisor may
                    # only read frames inside both the cut and tracked range.
                    lo, hi = e.interval(
                        dict(start=bounds[0], end=bounds[1]), self.n, self.fps
                    )
                    if not self.span[0] <= lo < hi <= self.span[1]:
                        raise ValueError("当前区间超出已分析范围，请先重新分析")
                    bounds = (
                        max(bounds[0], lo / self.fps),
                        min(bounds[1], hi / self.fps),
                    )
                mimo.segment(self.n, self.fps, bounds)
            except ValueError as exc:
                message.config(text=str(exc))
                return
            current_beats = list(beats)

            def done(d):
                if not w.winfo_exists():
                    return
                set_time(start, d["start"])
                set_time(end, d["end"])
                preset(d["speeds"])
                hero.set(str(d.get("hero", round((d["start"] + d["end"]) / 2, 3))))
                message.config(text=d["reason"])
                if (
                    music.get()
                    and data.get("beats_on", True)
                    and data.get("speed_on", True)
                ):
                    snap()

            message.config(text="模型正在分析…")
            self.job(
                lambda p: (
                    vision.plan(
                        self.path,
                        token,
                        task,
                        current_beats,
                        model,
                        service,
                        endpoint,
                        bounds=bounds,
                    )
                    if use_visual
                    else mimo.recommend(
                        self.adjusted,
                        self.fps,
                        token,
                        task,
                        model,
                        service,
                        endpoint,
                        bounds=bounds,
                    )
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
                if not before_beat:
                    before_beat[:] = speeds
                speeds[:] = controls
                draw()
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
                show_speed=data.get("show_speed", True),
                show_beats=data.get("show_beats", True),
                speed_on=data.get("speed_on", True),
                beats_on=data.get("beats_on", True),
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
            if before_beat:
                self.cut["pre_beat"] = before_beat.copy()
            self.cut["original_sound"] = data.get("original_sound", sound.get())
            self.cut["method"] = (
                "RIFE"
                if neural.get()
                else ("采样" if data.get("method") == "采样" else "光流")
            )
            self.retime_now()
            w.destroy()
            if render:
                self.export_timeline()
            else:
                self.note("曲线已更新，空格预览或点击导出视频")

        btn(row, "导出 60 fps", lambda: apply(True), "right", ACC)
        btn(row, "应用曲线", lambda: apply(False), "right")

    def api(self):
        if self.busy:
            return
        w = ui.popup(self.r)
        w.title("模型服务")
        w.config(bg=PANEL, padx=18, pady=12)
        w.transient(self.r)
        w.grab_set()
        label(w, "模型服务   ·   调参与 AI 剪辑共用", "top", FG, 14, True)
        label(
            w,
            "仅点击保存后写入本机加密配置。测试及调参不发送画面，可能产生费用。",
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
        use_stats = tk.BooleanVar(value=False)
        ready = self.rows is not None and not batch.issue(batch.state(self))
        tk.Checkbutton(
            w,
            text="附上保留段的匿名运动统计，让模型选择防抖模式"
            if ready
            else "分析片段后可附上运动统计，让模型选择防抖模式",
            variable=use_stats,
            state="normal" if ready else "disabled",
            bg=PANEL,
            fg=FG,
            selectcolor=BG,
            activebackground=PANEL,
            activeforeground=FG,
        ).pack(anchor="w", pady=2)
        status = label(w, "", "top", DIM, 9)
        self.editor_status = status
        urlvar = w.urlvar = tk.StringVar()
        fields[0].config(textvariable=urlvar)
        urlvar.trace_add("write", lambda *_: fields[2].delete(0, "end"))

        def load(_=None):
            service = choice.get()
            try:
                item = vault.read()["items"].get(service)
                status.config(
                    text="已载入本机配置" if item else "修改地址会清空当前输入的密钥"
                )
            except Exception:
                item = None
                status.config(text="无法读取已保存的配置")
            for f, value in zip(fields, item or (*SERVICES[service], "")):
                f.delete(0, "end")
                f.insert(0, value)

        choice.bind("<<ComboboxSelected>>", load)
        choice.set(self.provider()[0])
        load()
        fields[3].insert(0, "减少手持抖动，保留横向运镜，最多放大 12%")

        def apply(action):
            if self.busy:
                return
            name = choice.get()
            url, model, key, goal = [f.get().strip() for f in fields]
            try:
                if action == "forget":
                    vault.save(name, None)
                    load()
                    status.config(text="已清除此服务的本机配置")
                    return
                validate(url, model, goal if action == "apply" else "ok")
                stats = None
                modes = ()
                if action == "apply" and use_stats.get():
                    lo, hi, _, _ = mimo.segment(
                        self.n, self.fps, (self.cut["start"], self.cut["end"])
                    )
                    left, right = self.active_span()
                    stats = mimo.describe(
                        self.adjusted[max(lo, left) : min(hi, right)],
                        self.size,
                        self.fps,
                    )
                    modes = tuple(
                        k
                        for k in PROFILES
                        if (k in ("商品环绕", "盒装防抖")) == (self.mode == 4)
                    )
                if not key and url.startswith("https://"):
                    raise ValueError("请填写 API Key")
                if action == "save":
                    vault.save(name, [url, model, key])
                    status.config(text="已保存 · AI 剪辑会使用此配置")
                    self.note("已保存模型服务 · " + name)
                    return
            except ValueError as exc:
                status.config(text=str(exc)[:75])
                return
            except Exception:
                status.config(text="无法保存配置，请检查系统用户和目录权限")
                return

            def done(params):
                if action == "test":
                    self.note("模型连接成功")
                    if w.winfo_exists():
                        status.config(text="连接成功 · 点击保存后可在 AI 剪辑中使用")
                    return
                mode = params.pop("mode", None)
                if mode:
                    self.use_profile(mode)
                for k, v in params.items():
                    self.v[k].set(v)
                    if k in self.labels:
                        self.labels[k].config(text=f"{v}%")
                self.update()
                self.note(
                    "模型参数已应用"
                    if self.rows is not None
                    else "已更新参数，分析视频后查看效果"
                )
                if w.winfo_exists():
                    status.config(
                        text=f"{mode or '已应用'}  ·  强度 {params['strength']}%   平滑 {params['smooth']}%   保留 {params['keep']}%   放大上限 {params['zoom']}%"
                    )

            status.config(text="等待模型响应…")
            self.job(
                lambda p: (
                    complete(name, url, model, key, "请只回复 OK", 64)
                    if action == "test"
                    else suggest(name, url, model, key, goal, stats=stats, modes=modes)
                ),
                done,
            )

        row = frame(w)
        for title, action in [
            ("保存配置", "save"),
            ("测试连接", "test"),
            ("发送并应用建议", "apply"),
            ("忘记配置", "forget"),
        ]:
            btn(
                row,
                title,
                lambda a=action: apply(a),
                bg=ACC if action == "save" else GRAY,
            )

    def provider(self):
        try:
            d = vault.read()
            name = d.get("active")
            if name in SERVICES and name in d["items"]:
                return (name, *d["items"][name])
        except Exception:
            pass
        return ("小米 MiMo", *SERVICES["小米 MiMo"], "")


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
    ui.reveal(root, 180)
    app = App(root)
    root.update_idletasks()
    for path in sys.argv[1:]:
        if path == "--lan":
            app.lan(auto=True)
        elif path.lower().endswith((".aps", ".apsbatch", projects.EXT)):
            app.open_project(path)
        else:
            app.load(path)
    root.mainloop()
