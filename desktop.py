"""Presentation of the Windows editor. All actions are handled by App and Studio."""

import tkinter as tk
from tkinter import font as tkfont

import cv2 as cv
import numpy as np

import rhythm

BG = "#0b0b0d"
PANEL = "#1c1c1e"
GRAY = "#2c2c2e"
FG = "#f5f5f7"
DIM = "#ababaf"
ACC = "#007aff"
BLUE = "#55afff"
GREEN = "#54da90"
GOLD = "#ffd60a"
LINE = "#363639"
TINT = "#12304d"
INK = "#08080a"
FONT = "Microsoft YaHei UI"


def face(size=13, bold=False):
    return (FONT, -size, "bold" if bold else "normal")


def rgb(color):
    return tuple(bytes.fromhex(color[1:]))[::-1]


def rounded(c, x, y, w, h, r, fill, **opts):
    r = min(r, w / 2, h / 2)
    b, d = x + w, y + h
    return c.create_polygon(
        x + r,
        y,
        b - r,
        y,
        b,
        y,
        b,
        y + r,
        b,
        d - r,
        b,
        d,
        b - r,
        d,
        x + r,
        d,
        x,
        d,
        x,
        d - r,
        x,
        y + r,
        x,
        y,
        smooth=True,
        splinesteps=14,
        fill=fill,
        **opts,
    )


def surface(c, x, y, w, h, r, fill, outline=None, knob=None):
    """Cache antialiased backplates for the small controls (never video frames)."""
    w, h = round(w), round(h)
    if w < 2 or h < 2:
        return
    key = (w, h, r, fill, c["bg"], outline, knob)
    if getattr(c, "plate_key", None) != key:
        yy, xx = np.ogrid[:h, :w]
        dx = np.maximum(0, np.abs(xx + 0.5 - w * 0.5) - w * 0.5 + r)
        dy = np.maximum(0, np.abs(yy + 0.5 - h * 0.5) - h * 0.5 + r)
        edge = r + 0.5 - np.hypot(dx, dy)

        def blend(a, b, alpha):
            return a + (np.array(rgb(b)) - a) * alpha.clip(0, 1)[:, :, None]

        image = blend(np.array(rgb(c["bg"])), outline or fill, edge)
        if outline:
            image = blend(image, fill, edge - 1.5)
        if knob is not None:
            image = blend(
                image,
                "#ffffff",
                h * 0.5 - 1.5 - np.hypot(xx + 0.5 - knob, yy + 0.5 - h * 0.5),
            )
        c.plate = tk.PhotoImage(
            master=c,
            data=cv.imencode(".ppm", np.uint8(image + 0.5))[1].tobytes(),
            format="PPM",
        )
        c.plate_key = key
    c.create_image(round(x), round(y), image=c.plate, anchor="nw")


def symbol(owner, name, color, bg, size=18):
    """Render small line icons once per colour/size with the existing OpenCV runtime."""
    root = owner.winfo_toplevel()
    if not hasattr(root, "_symbols"):
        root._symbols = {}
    key = (name, color, bg, size)
    if key in root._symbols:
        return root._symbols[key]
    img = np.full((120, 120, 3), rgb(bg), np.uint8)
    col = rgb(color)

    def point(x, y):
        return round(5 * x), round(5 * y)

    def line(*xy, thickness=9):
        pts = np.array([point(x, y) for x, y in zip(xy[::2], xy[1::2])], np.int32)
        cv.polylines(img, [pts], False, col, thickness, cv.LINE_AA)

    def circle(x, y, r, solid=False):
        cv.circle(img, point(x, y), round(r * 5), col, -1 if solid else 9, cv.LINE_AA)

    def triangle(x=6, flip=1):
        cv.fillConvexPoly(
            img,
            np.array([point(x, 4), point(x + flip * 13, 12), point(x, 20)]),
            col,
            cv.LINE_AA,
        )

    if name in ("target", "box", "mark"):
        for x, dx in ((3, 1), (21, -1)):
            for y, dy in ((3, 1), (21, -1)):
                line(x + dx * 5, y, x, y, x, y + dy * 5)
        if name == "target":
            circle(12, 12, 3.5)
        if name == "box":
            line(8, 8, 16, 8, 16, 16, 8, 16, 8, 8)
        if name == "mark":
            line(8, 12, 12, 12, 12, 8, 12, 16, 12, 12, 16, 12)
    elif name == "point":
        circle(12, 12, 8)
        circle(12, 12, 2, True)
    elif name == "multi":
        line(5, 17, 12, 5, 19, 17, 5, 17)
        for x, y in [(5, 17), (12, 5), (19, 17)]:
            circle(x, y, 2.5, True)
    elif name == "product":
        line(12, 2, 21, 7, 21, 17, 12, 22, 3, 17, 3, 7, 12, 2)
        line(3, 7, 12, 12, 21, 7)
        line(12, 12, 12, 22)
    elif name == "plus":
        line(4, 12, 20, 12)
        line(12, 4, 12, 20)
    elif name == "upload":
        line(4, 11, 4, 21, 20, 21, 20, 11)
        line(12, 15, 12, 2)
        line(7, 7, 12, 2, 17, 7)
    elif name == "folder":
        line(2, 19, 2, 5, 9, 5, 12, 8, 22, 8, 22, 19, 2, 19)
        line(3, 11, 21, 11)
    elif name == "save":
        line(4, 12, 4, 20, 20, 20, 20, 12)
        line(12, 2, 12, 15)
        line(7, 10, 12, 15, 17, 10)
    elif name == "star":
        for x, y, r in [(9, 14, 9), (18, 5, 5)]:
            pts = [
                point(x + r * np.cos(t) ** 3, y + r * np.sin(t) ** 3)
                for t in np.linspace(0, 2 * np.pi, 40)
            ]
            cv.fillPoly(img, [np.array(pts)], col, cv.LINE_AA)
    elif name == "sliders":
        for x, y in [(8, 5), (16, 12), (9, 19)]:
            line(3, y, 21, y, thickness=7)
            circle(x, y, 2.6, True)
    elif name == "play":
        triangle(7)
    elif name == "pause":
        for x in (8, 16):
            line(x, 5, x, 19, thickness=18)
    elif name in ("first", "prev", "next"):
        if name == "next":
            triangle(4)
            line(20, 5, 20, 19)
        elif name == "prev":
            triangle(20, -1)
            line(4, 5, 4, 19)
        else:
            line(3, 4, 3, 20)
            line(12, 6, 6, 12, 12, 18)
            line(21, 6, 15, 12, 21, 18)
    elif name == "repeat":
        cv.ellipse(img, (60, 64), (40, 40), 0, 205, 515, col, 9, cv.LINE_AA)
        line(4, 3, 4, 10, 11, 10)
    elif name in ("audio", "mute"):
        line(3, 9, 7, 9, 12, 5, 12, 19, 7, 15, 3, 15, 3, 9)
        if name == "audio":
            for rad in (32, 50):
                cv.ellipse(img, (52, 60), (rad, rad), 0, -40, 40, col, 8, cv.LINE_AA)
        else:
            line(16, 9, 22, 15)
            line(16, 15, 22, 9)
    elif name == "music":
        line(9, 17, 9, 6, 20, 4, 20, 15)
        circle(6, 17, 3.5, True)
        circle(17, 15, 3.5, True)
    elif name == "beats":
        for x, h in [(3, 3), (8, 7), (13, 10), (18, 6), (22, 2)]:
            line(x, 12 - h, x, 12 + h, thickness=8)
    elif name == "expand":
        line(4, 11, 4, 4, 11, 4)
        line(13, 20, 20, 20, 20, 13)
        line(4, 4, 10, 10)
        line(20, 20, 14, 14)
    elif name == "shrink":
        line(4, 10, 10, 10, 10, 4)
        line(14, 20, 14, 14, 20, 14)
        line(4, 4, 10, 10)
        line(20, 20, 14, 14)
    elif name == "down":
        line(5, 9, 12, 16, 19, 9)
    elif name == "cut":
        line(3, 12, 20, 12)
        line(7, 5, 7, 19)
        line(17, 5, 17, 19)
    elif name == "film":
        line(3, 5, 21, 5, 21, 19, 3, 19, 3, 5)
        line(7, 5, 7, 19)
        line(17, 5, 17, 19)
    elif name == "curve":
        line(2, 18, 6, 18, 9, 16, 14, 8, 17, 6, 22, 6)
        circle(12, 11, 2.4, True)
    else:
        raise ValueError(name)
    icon = tk.PhotoImage(
        master=root,
        data=cv.imencode(
            ".ppm", cv.resize(img, (size, size), interpolation=cv.INTER_AREA)
        )[1].tobytes(),
        format="PPM",
    )
    root._symbols[key] = icon
    return icon


def row(parent, height, bg=None, **pack):
    f = tk.Frame(parent, bg=bg or parent["bg"], height=height)
    f.pack(fill="x", **pack)
    f.pack_propagate(False)
    return f


def text(parent, caption, color=FG, size=13, bold=False, side="left", **kw):
    widget = tk.Label(
        parent,
        text=caption,
        fg=color,
        bg=parent["bg"],
        font=face(size, bold),
        bd=0,
        padx=0,
        pady=0,
        **kw,
    )
    widget.pack(side=side)
    return widget


def rule(parent, pad=0):
    f = tk.Frame(parent, height=1, bg=LINE)
    f.pack(fill="x", pady=pad)
    return f


class Action(tk.Canvas):
    """One focusable command, segment, or circular tracking tool."""

    def __init__(
        self,
        parent,
        caption,
        command,
        width,
        height=32,
        *,
        icon=None,
        kind="plain",
        size=13,
        radius=10,
        active=False,
        tip=None,
    ):
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=parent["bg"],
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )
        self.caption, self.command, self.glyph, self.style = (
            caption,
            command,
            icon,
            kind,
        )
        self.active, self.font_size, self.radius = active, size, radius
        self.hot = self.down = False
        self.bind("<Configure>", self.paint)
        self.bind("<FocusIn>", self.paint)
        self.bind("<FocusOut>", self.paint)
        self.bind("<Enter>", lambda e: self.hover(True))
        self.bind("<Leave>", lambda e: self.hover(False))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self.tip = tip
        if tip:
            self.bind("<Enter>", self.show_tip, add=True)
            self.bind("<Leave>", self.hide_tip, add=True)
            self.bind("<Destroy>", self.hide_tip, add=True)

    def show_tip(self, event):
        def pop():
            if not self.hot or not self.winfo_viewable():
                return
            self.bubble = b = tk.Toplevel(self)
            b.overrideredirect(True)
            b.geometry(
                f"+{self.winfo_rootx()}+{self.winfo_rooty() + self.winfo_height() + 3}"
            )
            tk.Label(
                b, text=self.tip, font=face(12), bg=GRAY, fg=FG, padx=8, pady=4
            ).pack()

        self.timer = self.after(520, pop)

    def hide_tip(self, event=None):
        if getattr(self, "timer", None):
            self.after_cancel(self.timer)
            self.timer = None
        if getattr(self, "bubble", None):
            self.bubble.destroy()
            self.bubble = None

    def invoke(self, event=None):
        self.hide_tip()
        self.command()
        return "break"

    def press(self, event):
        self.hide_tip()
        self.down = True
        self.paint()

    def release(self, event):
        fire = (
            self.down
            and 0 <= event.x < self.winfo_width()
            and 0 <= event.y < self.winfo_height()
        )
        self.down = False
        self.paint()
        if fire:
            self.invoke()

    def hover(self, on):
        self.hot = on
        self.paint()

    def set(self, *, active=None, caption=None, icon=None, style=None):
        if active is not None:
            self.active = active
        if caption is not None:
            self.caption = caption
        if icon is not None:
            self.glyph = icon
        if style is not None:
            self.style = style
        self.paint()

    def paint(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3 or h < 3:
            return
        self.delete("all")
        mode = self.style
        hover = self.hot or self.down
        color = FG
        base = self["bg"]
        if mode == "primary":
            base = "#0063d6" if self.down else "#2892ff" if hover else ACC
        elif mode == "cancel":
            base = "#d83c38"
        elif mode == "accent":
            base = "#19416a" if hover else TINT
            color = BLUE
        elif mode == "quiet":
            base = "#38383c" if hover else GRAY
        elif mode == "segment":
            base = "#525256" if self.active else "#39393c" if hover else self["bg"]
            color = FG if self.active or hover else DIM
        elif mode == "play":
            base = "#dddddf" if hover else FG
            color = INK
        elif mode == "link":
            color = FG if hover else BLUE
        elif mode == "hud":
            color = BLUE if self.active else DIM
        elif hover:
            base = "#303035"
        if mode == "mode":
            color = BLUE if self.active else FG if hover else DIM
            disk = TINT if self.active else "#3a3a3c" if hover else GRAY
            d = min(h - 21, 38, w - 3)
            x = w / 2
            y = (h - 19) / 2
            surface(
                self,
                x - d / 2,
                y - d / 2,
                d,
                d,
                d / 2,
                disk,
                BLUE if self.active else None,
            )
            self.create_image(x, y, image=symbol(self, self.glyph, color, disk, 21))
            self.create_text(x, h - 10, text=self.caption, font=face(12), fill=color)
        else:
            if base != self["bg"]:
                surface(self, 0, 0, w, h, min(w / 2, h / 2, self.radius), base)
            x = w / 2
            if self.glyph:
                n = 18 if mode != "play" else 21
                length = (
                    tkfont.Font(
                        root=self, font=face(self.font_size, mode == "primary")
                    ).measure(self.caption)
                    if self.caption
                    else 0
                )
                self.create_image(
                    x - ((length + 6) / 2 if length else 0),
                    h / 2,
                    image=symbol(self, self.glyph, color, base, n),
                )
                x += (n + 6) / 2
            if self.caption:
                self.create_text(
                    x,
                    h / 2,
                    text=self.caption,
                    fill=color,
                    font=face(self.font_size, mode == "primary"),
                )
        if self.focus_get() == self:
            rounded(self, 1, 1, w - 2, h - 2, self.radius, "", outline=BLUE, width=2)


class Toggle(Action):
    def __init__(self, parent, name, var, cmd):
        self.var = var

        def toggle():
            var.set(not var.get())
            cmd()

        super().__init__(parent, name, toggle, 110, 32)
        var.trace_add("write", self.paint)

    def paint(self, *_):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        x = w - 21
        y = h / 2
        self.create_text(
            3,
            y,
            text=self.caption,
            anchor="w",
            fill=FG if not self.hot else BLUE,
            font=face(13),
        )
        on = self.var.get()
        surface(
            self,
            x - 18,
            y - 11,
            36,
            22,
            11,
            "#30d158" if on else "#55555a",
            BLUE if self.focus_get() == self else None,
            25 if on else 11,
        )


def action(parent, caption, cmd, width, side="left", gap=2, **kw):
    b = Action(parent, caption, cmd, width, **kw)
    b.pack(side=side, padx=gap)
    return b


def segments(parent, items, fn, default, width, side="left"):
    bar = tk.Canvas(
        parent, width=width, height=32, bg=parent["bg"], bd=0, highlightthickness=0
    )
    if side:
        bar.pack(side=side)
    else:
        bar.place(relx=0.5, rely=0.5, anchor="center")
    surface(bar, 0, 0, width, 32, 10, GRAY)
    buttons = []
    for i, title in enumerate(items):
        b = Action(
            bar,
            title,
            lambda i=i: fn(i),
            1,
            kind="segment",
            active=i == default,
            radius=7,
            size=13,
        )
        b.configure(bg=GRAY)
        x = 3 + round((width - 6) * i / len(items))
        b.place(
            x=x, y=3, width=round((width - 6) * (i + 1) / len(items)) + 3 - x, height=26
        )
        buttons.append(b)
    return buttons


def toolbar(app, root, menus):
    top = row(root, 58, BG, padx=14)
    logo = text(top, "")
    logo.configure(image=symbol(logo, "target", BLUE, BG, 31))
    text(top, "AI Point", size=19, bold=True).pack_configure(padx=(8, 20))
    for name, entries in menus:
        b = tk.Menubutton(
            top,
            text=name,
            bg=BG,
            fg=FG,
            activebackground=GRAY,
            activeforeground=FG,
            font=face(13),
            padx=11,
            pady=5,
            relief="flat",
            bd=0,
            cursor="hand2",
        )
        menu = tk.Menu(
            b, tearoff=False, bg=PANEL, fg=FG, activebackground=ACC, activeforeground=FG
        )
        for title, fn in entries:
            menu.add_command(label=title, command=fn)
        b.config(menu=menu)
        b.pack(side="left")
    action(
        top,
        "导出视频",
        app.export_timeline,
        114,
        "right",
        4,
        icon="upload",
        kind="primary",
        height=36,
        radius=18,
    )
    action(
        top,
        "AI 剪辑",
        app.edit,
        100,
        "right",
        5,
        icon="star",
        kind="accent",
        radius=18,
        height=36,
    )
    app.lan_btn = action(top, "局域网", app.lan, 80, "right", kind="link")
    action(top, "模型服务", app.api, 99, "right", 5, icon="sliders")
    action(
        top, "导入视频", app.load, 100, "right", 5, icon="plus", kind="link", size=14
    )
    st = row(root, 28, BG, side="bottom", padx=18)
    app.network_label = text(st, "●   本地模式", GREEN, 12)
    app.cache_label = text(st, "GPU 自动  ·  轻量预览", DIM, 12)
    app.cache_label.pack_configure(padx=18)
    app.info = text(st, "", DIM, 12, side="right")
    app.status = text(st, "导入视频或打开项目", DIM, 12, anchor="w")
    app.status.pack_configure(fill="x", expand=True)


def round_panel(panel, radius=15):
    # Corners stay in the padding and do not cover the content or steal gestures.
    y, x = np.ogrid[:radius, :radius]
    alpha = (radius + 0.5 - np.hypot(radius - x - 0.5, radius - y - 0.5)).clip(0, 1)
    corners = np.array(rgb(BG)) + (np.array(rgb(PANEL)) - rgb(BG)) * alpha[:, :, None]
    for j in range(4):
        tile = np.rot90(corners.astype(np.uint8), j)
        img = tk.PhotoImage(
            master=panel, data=cv.imencode(".ppm", tile)[1].tobytes(), format="PPM"
        )
        corner = tk.Label(panel, image=img, bd=0, padx=0, pady=0, highlightthickness=0)
        corner.tile = img
        corner.place(
            relx=int(j >= 2),
            rely=int(j in (1, 2)),
            anchor=("nw", "sw", "se", "ne")[j],
            bordermode="outside",
        )


def sidebar(app, parent):
    panel = tk.Frame(parent, bg=PANEL, padx=14, pady=8, width=244)
    panel.pack(side="left", fill="y")
    panel.pack_propagate(False)
    round_panel(panel)
    app.sidebar = panel
    header = row(panel, 40)
    text(header, "素材库", size=16, bold=True)
    app.count = text(header, "0", DIM, 13)
    app.count.pack_configure(padx=9)
    action(header, "", app.load, 30, "right", kind="link", icon="plus", tip="导入视频")
    action(header, "批量分析", app.batch, 80, "right", kind="accent", height=29)
    buttons = row(panel, 43, side="bottom")
    action(buttons, "打开项目", app.open_project, 101, kind="quiet", icon="folder")
    action(buttons, "保存项目", app.save, 101, "right", kind="quiet", icon="save")
    app.library(panel)
    rule(panel, 3)
    header = row(panel, 31)
    text(header, "跟踪点", size=15, bold=True)
    action(header, "清空", app.clear, 44, "right", kind="link")
    viewport = tk.Canvas(panel, bg=PANEL, highlightthickness=0, bd=0, height=1)
    viewport.pack(fill="both", expand=True)
    body = tk.Frame(viewport, bg=PANEL, width=214)
    item = viewport.create_window(0, 0, window=body, width=214, anchor="nw")

    def fit(event):
        viewport.configure(scrollregion=viewport.bbox(item))

    body.bind("<Configure>", fit)

    def wheel(event):
        if body.winfo_height() > viewport.winfo_height():
            viewport.yview_scroll(-1 if event.delta > 0 else 1, "units")

    app.tracklist = text(
        body,
        "自动检测画面特征",
        BLUE,
        13,
        side="top",
        justify="left",
        anchor="nw",
        wraplength=210,
    )
    app.tracklist.pack_configure(fill="x", pady=(1, 4))
    app.tracking_info = text(body, "", DIM, 13, side="top", justify="left", anchor="nw")
    app.tracking_info.pack_configure(fill="x")
    for v in (viewport, body, app.tracklist, app.tracking_info):
        v.bind("<MouseWheel>", wheel)


def inspector(app, parent, profiles, limits):
    panel = tk.Frame(parent, bg=PANEL, padx=14, pady=8, width=304)
    panel.pack(side="right", fill="y")
    panel.pack_propagate(False)
    round_panel(panel)
    app.inspector = panel
    bottom = row(panel, 50, side="bottom")
    app.start = action(
        bottom,
        "开始分析",
        app.analyze,
        268,
        kind="primary",
        icon="target",
        height=39,
        radius=13,
        size=14,
    )
    app.start.pack_configure(expand=True, fill="x")
    app.crop = tk.Label(panel, text="", font=face(12), fg=GREEN, bg=PANEL, bd=0)
    body = tk.Frame(panel, bg=PANEL)
    body.pack(fill="both", expand=True)
    head = row(body, 43)
    text(head, "防抖设置", size=16, bold=True)
    app.profile = tk.StringVar(value="自定义")
    menu = tk.Menu(
        head,
        tearoff=0,
        font=face(),
        bg=GRAY,
        fg=FG,
        activebackground=ACC,
        activeforeground=FG,
    )

    def popup():
        menu.tk_popup(
            picker.winfo_rootx(), picker.winfo_rooty() + picker.winfo_height()
        )

    picker = action(head, "自定义", popup, 115, "right", kind="quiet", icon="down")
    for name in profiles:
        menu.add_command(label=name, command=lambda name=name: app.use_profile(name))
    app.profile.trace_add("write", lambda *_: picker.set(caption=app.profile.get()))
    heading = row(body, 30)
    text(heading, "跟踪方式", DIM, 12)
    import batch

    quality_menu = tk.Menu(heading, tearoff=False, bg=PANEL, fg=FG)

    def quality_popup():
        quality_menu.tk_popup(
            quality_btn.winfo_rootx(),
            quality_btn.winfo_rooty() + quality_btn.winfo_height(),
        )

    quality_btn = action(
        heading,
        batch.QUALITY[app.quality.get()],
        quality_popup,
        134,
        "right",
        kind="accent",
        height=28,
        icon="down",
        tip="选择跟踪代理分辨率，导出读取原片",
    )
    for scale, name in batch.QUALITY.items():
        quality_menu.add_command(label=name, command=lambda s=scale: app.quality.set(s))
    app.quality.trace_add(
        "write", lambda *_: quality_btn.set(caption=batch.QUALITY[app.quality.get()])
    )
    tools = row(body, 69)
    app.modes = []
    for i, (caption, glyph, tip) in enumerate(
        [
            ("全局", "target", "全局防抖"),
            ("单点", "point", "单点跟踪"),
            ("多点", "multi", "多点跟踪"),
            ("AI 框选", "box", "拖框跟踪目标"),
            ("商品", "product", "商品锁定"),
        ]
    ):
        b = Action(
            tools,
            caption,
            lambda i=i: app.choose(i),
            1,
            65,
            kind="mode",
            icon=glyph,
            active=i == 0,
            tip=tip,
        )
        b.pack(side="left", expand=True, fill="x")
        app.modes.append(b)
    divider = rule(body, 9)
    app.v = {}
    app.labels = {}
    app.parameters = []
    for k, name, val in [
        ("strength", "稳定强度", 85),
        ("smooth", "平滑程度", 55),
        ("keep", "运镜保留", 65),
        ("zoom", "最大放大", 115),
    ]:
        line = row(body, 40)
        app.parameters.append(line)
        title = text(line, name, size=13)
        value = text(line, str(val) + "%", BLUE, 13, side="right", width=5, anchor="e")
        app.labels[k] = value
        var = app.v[k] = tk.IntVar(value=val)
        bar = app.slider(line, var, *limits[k], value)
        if k == "keep":
            app.keep_bar, app.keep_title = bar, title
    separator = rule(body, 9)
    app.toggles = []
    for j, (k, name, default) in enumerate(
        [
            ("lock", "位置锁定", False),
            ("rotate", "旋转补偿", True),
            ("scale", "缩放补偿", False),
            ("crop", "自动裁切", True),
        ]
    ):
        if not j % 2:
            line = row(body, 37)
        var = app.v[k] = tk.BooleanVar(value=default)
        if k == "lock":
            var.trace_add("write", app.lock_indicator)
        switch = Toggle(line, name, var, app.update)
        switch.pack(
            side="left", fill="x", expand=True, padx=(0, 8) if not j % 2 else (8, 0)
        )
        app.toggles.append(switch)

    def layout(event):
        h = event.height
        low = h < 380
        roomy = h >= 516
        head.configure(height=43 if roomy else 36)
        if roomy:
            heading.pack(before=tools, fill="x")
        else:
            heading.pack_forget()
        tools.configure(height=69 if roomy else 55)
        for line in app.parameters:
            line.configure(height=40 if roomy else 30 if not low else 24)
        for t in app.toggles[::2]:
            t.master.configure(height=37 if roomy else 30 if not low else 26)
        for bar in [divider, separator]:
            bar.pack_configure(pady=9 if roomy else 4 if not low else 2)
        bottom.configure(height=50 if roomy else 41)
        app.start.configure(height=39 if roomy else 34)
        if low:
            app.crop.pack_forget()
            app.crop.place(in_=bottom, relx=0, rely=0.5, anchor="w")
            app.start.pack_configure(padx=(106, 0))
        else:
            app.crop.place_forget()
            app.crop.pack(side="bottom", before=body, pady=1)
            app.start.pack_configure(padx=0)

    panel.bind("<Configure>", layout)


def monitor(app, parent):
    mid = tk.Frame(parent, bg=INK)
    mid.pack(side="left", expand=True, fill="both", padx=8)
    bar = row(mid, 47, padx=9)
    app.hudbtn = action(
        bar, "标记", app.overlay, 72, icon="mark", kind="hud", active=True
    )
    app.conf = text(bar, "", GREEN, 12, side="right")
    app.tabs = segments(bar, ["原片", "稳定后", "划线", "并排"], app.show, 2, 256, None)
    play = row(mid, 50, side="bottom", padx=10)
    app.tc = text(play, "00:00.00 / 00:00.00", DIM, 12)
    app.tc.config(font=("Consolas", -13))
    controls = tk.Frame(play, bg=INK)
    controls.place(relx=0.5, rely=0.5, anchor="center")
    for icon, fn, tip in [
        ("first", lambda: app.goto(0), "首帧"),
        ("prev", lambda: app.step(-1), "上一帧"),
        ("play", app.toggle, "播放或暂停  ·  空格"),
        ("next", lambda: app.step(1), "下一帧"),
        ("repeat", lambda: app.request(True, 0) if app.path else None, "从头播放"),
    ]:
        if icon == "play":
            app.pb = action(
                controls,
                "",
                fn,
                34,
                height=34,
                icon=icon,
                kind="play",
                radius=17,
                tip=tip,
            )
        else:
            action(controls, "", fn, 30, icon=icon, tip=tip, gap=1)
    app.expanded = False

    def enlarge():
        app.expanded = not app.expanded
        if app.expanded:
            app.sidebar.pack_forget()
            app.inspector.pack_forget()
        else:
            app.sidebar.pack(side="left", fill="y", before=mid)
            app.inspector.pack(side="right", fill="y", before=mid)
        expand.set(icon="shrink" if app.expanded else "expand")

    app.expand_button = expand = action(
        play, "", enlarge, 32, "right", icon="expand", tip="切换宽屏预览"
    )
    app.r.bind("<Escape>", lambda ev: enlarge() if app.expanded else None)
    app.audio_btn = action(
        play, "", app.toggle_audio, 34, "right", icon="audio", tip="切换预览声音"
    )
    app.can = tk.Canvas(mid, bg=INK, highlightthickness=0, bd=0, width=1, height=1)
    app.can.pack(fill="both", expand=True)
    app.welcome = Action(
        app.can,
        "导入视频",
        app.load,
        138,
        icon="plus",
        kind="primary",
        height=39,
        radius=20,
        size=15,
    )

    def resize(ev):
        app.shelf.config(height=max(76, min(218, ev.height - 255)))

    parent.bind("<Configure>", resize)


def empty_stage(app, w, h):
    c = app.can
    x, y = w / 2, h / 2
    if h >= 180:
        c.create_image(x, y - 65, image=symbol(c, "target", BLUE, INK, 55))
    c.create_text(x, y - 10, text="导入一段视频", font=face(21, True), fill=FG)
    c.create_text(
        x, y + 21, text="选择本地视频，或打开已保存的项目", font=face(13), fill=DIM
    )
    c.create_window(x, y + 68, window=app.welcome)


def timeline_tools(app, r):
    top = row(r, 48, PANEL, side="bottom", pady=(8, 0))
    top.configure(padx=12)
    for title, width, cmd, icon in [
        ("入点  [", 65, lambda: app.trim(True), None),
        ("出点  ]", 65, lambda: app.trim(False), None),
        ("全片", 54, lambda: app.trim(None), None),
        ("常速", 70, app.reset_speed, "repeat"),
        ("配乐", 72, app.music, "music"),
        ("120 BPM", 78, lambda: app.set_music(rhythm.DEMO), None),
        ("原声", 52, lambda: app.set_music(""), None),
        ("一键卡点", 96, app.align, "beats"),
    ]:
        if title in ("配乐", "常速"):
            tk.Frame(top, width=1, height=19, bg=LINE).pack(side="left", padx=5)
        action(
            top,
            title,
            cmd,
            width,
            icon=icon,
            kind="accent" if title == "一键卡点" else "plain",
        )
    names = ["采样", "光流", "RIFE"]
    buttons = segments(
        top, names, lambda i: app.change_method(names[i]), 1, 181, "right"
    )
    app.method_buttons = dict(zip(names, buttons))
    text(top, "60 fps 补帧", DIM, 12, side="right").pack_configure(padx=10)
    app.dur_label = text(top, "", BLUE, 13, side="right")
    app.dur_label.pack_configure(padx=5)
