"""Presentation of the Windows editor. All actions are handled by App and Studio."""

import time
import tkinter as tk
from tkinter import font as tkfont

import cv2 as cv
import numpy as np

import rhythm

import os, sys
from pathlib import Path


def motion_enabled():
    if os.name != "nt":
        return False
    import ctypes

    enabled = ctypes.c_int()
    # SPI_GETCLIENTAREAANIMATION follows the Windows animation preference.
    return bool(
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        and enabled.value
    )


def reveal(window, duration=145):
    """Fade a mapped window once. Never wait for animation before enabling input."""
    if not motion_enabled() or window.attributes("-alpha") != 1:
        return
    window.attributes("-alpha", 0.18)

    def mapped(event):
        if event.widget is not window:
            return
        window.unbind("<Map>", binding)
        _fade(window, time.perf_counter(), duration)

    def stop_fade(event):
        if event.widget is window and window.fade_timer is not None:
            window.after_cancel(window.fade_timer)

    window.fade_timer = None
    window.bind("<Destroy>", stop_fade, add=True)
    binding = window.bind("<Map>", mapped, add=True)


def _fade(window, start, duration):
    t = min(1, (time.perf_counter() - start) * 1000 / duration)
    window.attributes("-alpha", 1 - 0.82 * (1 - t) ** 3)
    if t < 1:
        window.fade_timer = window.after(15, _fade, window, start, duration)
    else:
        window.fade_timer = None


def popup(owner, **kw):
    window = tk.Toplevel(owner, **kw)
    reveal(window)
    return window


# Colors are shared with the timeline. Theme changes never re-open the video.
KEYS = "BG PANEL GRAY FG DIM ACC BLUE GREEN GOLD LINE TINT INK".split()
PALETTES = [
    "#09111e #142034 #213149 #f4f8ff #a7bbd4 #0a73f5 #74caff #59e2bf #ffd54e #2e415b #163d62 #080f1c".split(),
    "#e3edf8 #f7fbff #e2edf9 #122540 #4e6581 #0767df #005fbd #007b64 #be6b00 #cad9eb #d2e8ff #eaf3fe".split(),
]
THEME_FILE = (
    Path(os.getenv("LOCALAPPDATA", Path.home())) / "AIPointStabilizer" / "daylight"
)
light = THEME_FILE.exists()
BG, PANEL, GRAY, FG, DIM, ACC, BLUE, GREEN, GOLD, LINE, TINT, INK = PALETTES[light]


def toggle_theme(app):
    global light
    old = PALETTES[light]
    light = not light
    new = PALETTES[light]
    replace = dict(zip(old, new))
    globals().update(zip(KEYS, new))
    for key in KEYS:
        if hasattr(sys.modules["studio"], key):
            setattr(sys.modules["studio"], key, globals()[key])
    try:
        THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
        if light:
            THEME_FILE.touch()
        else:
            THEME_FILE.unlink(missing_ok=True)
    except OSError:
        app.note("本次主题已切换，偏好保存失败")

    def visit(widget):
        for attr in (
            "background",
            "foreground",
            "activeforeground",
            "activebackground",
            "highlightbackground",
            "troughcolor",
        ):
            try:
                old = str(widget.cget(attr))
                if old in replace:
                    widget.configure(**{attr: replace[old]})
            except tk.TclError:
                pass
        if hasattr(widget, "redraw_slider"):
            widget.redraw_slider()
        if hasattr(widget, "glass_bar"):
            widget.delete("all")
            surface(widget, 0, 0, widget.glass_bar, 32, 10, GRAY)
        if hasattr(widget, "round_tiles"):
            for tile in widget.round_tiles:
                tile.destroy()
            round_panel(widget)
        if isinstance(widget, Action):
            widget.paint()
        elif isinstance(widget, tk.Canvas):
            for item in widget.find_all():
                for attr in ("fill", "outline"):
                    try:
                        old = widget.itemcget(item, attr)
                        if old in replace:
                            widget.itemconfigure(item, **{attr: replace[old]})
                    except tk.TclError:
                        pass
        for child in widget.winfo_children():
            visit(child)

    visit(app.r)
    app.refresh_library()

    app.draw()
    if app.path:
        app.drawtime()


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
    if not hasattr(c, "plate_key"):
        # Tcl image deletion belongs to the UI thread even if a dialog's
        # callbacks remain reachable until cyclic garbage collection.
        c.bind("<Destroy>", lambda e: setattr(e.widget, "plate", None), add=True)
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
        # Curved inner reflection and a soft, directional specular rim.
        if knob is None and r >= 7 and fill != INK:
            nx = (xx + 0.5) / w
            ny = (yy + 0.5) / h
            rim = np.exp(-np.maximum(edge, 0) / 1.25) * np.clip(edge, 0, 1)
            glint = np.exp(-(((nx - 0.21 + ny * 0.09) / 0.34) ** 2))
            shine = (0.18 + 0.52 * glint) * (1 - ny) + 0.28 * nx * ny
            image = blend(
                image,
                "#ffffff",
                rim * shine
                + np.clip(edge, 0, 1) * (0.055 + 0.045 * glint) * (1 - ny) ** 2,
            )
            image = blend(image, "#70caff", rim * 0.19 * ny)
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
    key = (name, color, size)
    if key in root._symbols:
        return root._symbols[key]
    img = np.zeros((120, 120), np.uint8)
    col = 255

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
    # Center the painted bounds before downsampling. Transparent corners preserve
    # the underlying button's rim, including its hover and focus states.
    x, y, w, h = cv.boundingRect((img > 64).astype(np.uint8))
    affine = np.float32([[1, 0, (120 - w) / 2 - x], [0, 1, (120 - h) / 2 - y]])
    mask = cv.warpAffine(img, affine, (120, 120))
    rgba = np.empty((size, size, 4), np.uint8)
    rgba[:, :, :3] = rgb(color)
    rgba[:, :, 3] = cv.resize(mask, (size, size), interpolation=cv.INTER_AREA)
    icon = tk.PhotoImage(
        master=root, data=cv.imencode(".png", rgba)[1].tobytes(), format="png"
    )
    root._symbols[key] = icon
    return icon


def row(parent, height, bg=None, **pack):
    f = tk.Frame(parent, bg=bg or parent["bg"], height=height)
    f.pack(fill="x", **pack)
    f.pack_propagate(False)
    return f


def text(parent, caption, color=None, size=13, bold=False, side="left", **kw):
    widget = tk.Label(
        parent,
        text=caption,
        fg=color or FG,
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
            reveal(b, 100)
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
            color = "#ffffff"
            base = "#0063d6" if self.down else "#2892ff" if hover else ACC
        elif mode == "cancel":
            base = "#d83c38"
        elif mode == "accent":
            base = GRAY if hover else TINT
            color = BLUE
        elif mode == "quiet":
            base = LINE if hover else GRAY
        elif mode == "segment":
            base = LINE if self.active else TINT if hover else self["bg"]
            color = FG if self.active or hover else DIM
        elif mode == "play":
            base = "#dddddf" if hover else FG
            color = INK
        elif mode == "link":
            color = FG if hover else BLUE
        elif mode == "hud":
            color = BLUE if self.active else DIM
        elif hover:
            base = GRAY
        if mode == "mode":
            color = BLUE if self.active else FG if hover else DIM
            disk = TINT if self.active or hover else GRAY
            d = 2 * (min(h - 21, 38, w - 4) // 2)
            left = (w - d) // 2
            top = max(0, (h - d - 20) // 2)
            cx, cy = left + d // 2, top + d // 2
            surface(self, left, top, d, d, d / 2, disk, BLUE if self.active else None)
            self.create_image(cx, cy, image=symbol(self, self.glyph, color, disk, 20))
            self.create_text(
                cx, top + d + 11, text=self.caption, font=face(12), fill=color
            )
        else:
            if base != self["bg"]:
                surface(self, 0, 0, w, h, min(w / 2, h / 2, self.radius), base)
            style = face(self.font_size, mode == "primary")
            length = (
                tkfont.Font(root=self, font=style).measure(self.caption)
                if self.caption
                else 0
            )
            icon_size = (20 if mode == "play" else 18) if self.glyph else 0
            gap = 6 if self.glyph and self.caption else 0
            x = (w - icon_size - gap - length) // 2
            if self.glyph:
                self.create_image(
                    x,
                    (h - icon_size) // 2,
                    anchor="nw",
                    image=symbol(self, self.glyph, color, base, icon_size),
                )
                x += icon_size + gap
            if self.caption:
                self.create_text(
                    x, h // 2, anchor="w", text=self.caption, fill=color, font=style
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
    bar.glass_bar = width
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
    top = row(root, 68, BG, padx=18)
    app.brand = logo = text(top, "")
    logo.configure(image=app.mark)
    text(top, "AI Point", size=20, bold=True).pack_configure(padx=(9, 0))
    tk.Frame(top, width=1, height=22, bg=LINE).pack(side="left", padx=23)
    for name, entries in menus:
        b = tk.Menubutton(
            top,
            text=("项目" if name == "文件" else name),
            bg=BG,
            fg=FG,
            activebackground=GRAY,
            activeforeground=FG,
            font=face(13),
            padx=15,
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
        if name == "设置":
            import batch

            menu.add_separator()
            menu.add_command(
                label="切换主题    晨雾 / 月夜", command=lambda: toggle_theme(app)
            )
            proxy = tk.Menu(menu, tearoff=0, bg=PANEL, fg=FG)
            for width, caption in batch.QUALITY.items():
                proxy.add_radiobutton(label=caption, variable=app.quality, value=width)
            menu.add_cascade(label="跟踪代理", menu=proxy)
        b.config(menu=menu)
        b.pack(side="left")
    action(
        top,
        "导出",
        app.deliver,
        114,
        "right",
        9,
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
        9,
        icon="star",
        kind="accent",
        radius=18,
        height=36,
    )
    st = row(root, 28, BG, side="bottom", padx=18)
    app.lan_btn = action(st, "局域网", app.lan, 84, "right", kind="link", height=26)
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
    panel.round_tiles = []
    corners = np.array(rgb(BG)) + (np.array(rgb(PANEL)) - rgb(BG)) * alpha[:, :, None]
    for j in range(4):
        tile = np.rot90(corners.astype(np.uint8), j)
        img = tk.PhotoImage(
            master=panel, data=cv.imencode(".ppm", tile)[1].tobytes(), format="PPM"
        )
        corner = tk.Label(panel, image=img, bd=0, padx=0, pady=0, highlightthickness=0)
        panel.round_tiles.append(corner)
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
    header = row(panel, 48)
    text(header, "素材库", size=16, bold=True)
    app.count = text(header, "0", DIM, 13)
    app.count.pack_configure(padx=8)
    action(
        header,
        "导入",
        app.load,
        80,
        "right",
        kind="accent",
        icon="plus",
        height=32,
        radius=16,
        tip="添加一条或多条素材",
    )
    bottom = row(panel, 50, side="bottom")
    app.batch_button = action(
        bottom, "批量稳定", app.batch, 209, kind="quiet", height=38, radius=14
    )
    app.batch_button.pack_configure(expand=True, fill="x")
    import batch

    app.box_next = Action(
        bottom,
        "保存并下一条",
        lambda: batch.advance_guide(app),
        142,
        kind="primary",
        height=38,
        radius=14,
    )
    app.box_queue = []
    app.library(panel)
    app.shelf.pack_configure(fill="both", expand=True, pady=5)


def target_status(app, panel):
    rule(panel, 6)
    header = row(panel, 36)
    text(header, "当前目标", size=15, bold=True)
    app.track_crop = text(header, "", GREEN, 12)
    app.track_crop.pack_configure(padx=(12, 0))
    action(header, "清空", app.clear, 44, "right", kind="link")
    viewport = tk.Canvas(panel, bg=PANEL, highlightthickness=0, bd=0, height=1)
    viewport.pack(fill="both", expand=True)
    body = tk.Frame(viewport, bg=PANEL, width=266)
    item = viewport.create_window(0, 0, window=body, width=266, anchor="nw")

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
        wraplength=259,
    )
    app.tracklist.pack_configure(fill="x", pady=(1, 4))
    app.tracking_info = text(body, "", DIM, 13, side="top", justify="left", anchor="nw")
    app.tracking_info.pack_configure(fill="x", pady=(3, 0))
    app.target_view = viewport
    app.target_header = header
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
    nav = row(panel, 47)
    tracking = tk.Frame(panel, bg=PANEL)
    params = tk.Frame(panel, bg=PANEL)

    def page(i):
        for j, tab in enumerate(tabs):
            tab.set(active=j == i)
        (tracking, params)[1 - i].pack_forget()
        (tracking, params)[i].pack(fill="both", expand=True)

    tabs = segments(nav, ["主体跟踪", "防抖参数"], page, 0, 272, None)
    app.inspector_page = page
    body = params
    app.crop = tk.Label(params, text="", font=face(12), fg=GREEN, bg=PANEL, bd=0)
    head = row(body, 43)
    text(head, "防抖预设", size=16, bold=True)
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
        name, reason = app.suggestion()
        label = (
            "推荐 " + name + "  ·  " + reason
            if name
            else "分析并应用本地推荐"
            if app.rows is None
            else reason
        )
        menu.entryconfigure(
            0, label=label, state="normal" if name or app.rows is None else "disabled"
        )
        menu.tk_popup(
            picker.winfo_rootx(), picker.winfo_rooty() + picker.winfo_height()
        )

    picker = action(head, "自定义", popup, 115, "right", kind="quiet", icon="down")
    menu.add_command(label="分析并应用本地推荐", command=app.apply_suggestion)
    menu.add_separator()
    hints = {
        "急抖修复": "横跳、突然颠簸",
        "推拉防抖": "远近呼吸",
        "云台步行": "上下起伏",
        "步行强稳": "多向晃动与旋转",
        "横移跟拍": "保留横向运镜",
        "定机位": "固定构图",
        "低裁切": "画面边缘优先",
        "商品环绕": "绕拍主体",
        "盒装防抖": "保持直边",
        "手持轻稳": "细微手震",
    }
    for name in profiles:
        menu.add_command(
            label=name + "    " + hints[name],
            command=lambda name=name: app.use_profile(name),
        )
    app.profile.trace_add("write", lambda *_: picker.set(caption=app.profile.get()))
    body = tracking
    heading = row(body, 41)
    text(heading, "跟踪代理", DIM, 13)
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
    tools = row(body, 64)
    app.modes = []
    for i, (caption, glyph, tip) in enumerate(
        [
            ("全局", "target", "全局防抖"),
            ("单点", "point", "单点跟踪"),
            ("多点", "multi", "多点跟踪"),
            ("框选", "box", "拖框跟踪目标"),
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
    subjects = row(body, 48)
    action(
        subjects,
        "识别 / 自定义主体",
        app.subjects,
        164,
        icon="target",
        kind="accent",
        height=32,
        radius=16,
    )
    action(
        subjects,
        "定位跟丢",
        app.weak_frame,
        88,
        kind="quiet",
        height=32,
        radius=16,
        tip="跳到下一段低置信度轨迹",
    )
    target_status(app, tracking)
    body = params
    divider = rule(body, 6)
    app.v = {}
    app.labels = {}
    app.parameters = []
    for k, name, val in [
        ("strength", "稳定强度", 85),
        ("smooth", "平滑程度", 55),
        ("keep", "运镜保留", 65),
        ("zoom", "最大放大", 115),
    ]:
        line = row(body, 34)
        app.parameters.append(line)
        title = text(line, name, size=13, width=9, anchor="w")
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
            ("scale", "Z 轴缩放", False),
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
        height = event.height
        compact = height < 408
        app.target_header.configure(height=27 if compact else 37)
        app.tracking_info.configure(font=face(12 if compact else 13))
        app.target_view.configure(yscrollincrement=14)
        if compact:
            app.tracking_info.pack_forget()
        elif not app.tracking_info.winfo_manager():
            app.tracking_info.pack(fill="x", side="top", pady=(4, 0))
        roomy = height > 505
        head.configure(height=35 if compact else 49)
        heading.configure(height=34 if compact else 42)
        subjects.configure(height=38 if compact else 52)
        tools.configure(height=55 if compact else 73)
        nav.configure(height=39 if compact else 49)
        for line in app.parameters:
            line.configure(height=26 if compact else 42 if roomy else 33)
        for t in app.toggles[::2]:
            t.master.configure(height=27 if compact else 41 if roomy else 32)
        for bar in (divider, separator):
            bar.pack_configure(pady=3 if compact else 7)
        bottom.configure(height=45 if compact else 52)
        app.start.configure(height=35 if compact else 40)

    app.crop.pack(side="top", pady=4)
    page(0)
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
        ("first", app.seek_in, "回到入点"),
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


def empty_stage(app, w, h):
    c = app.can
    x, y = w / 2, h / 2
    if w > 24 and h > 24:
        # Render a low-resolution ambient field once per resize. Refract it through
        # the rounded edge of the import panel. Video frames never use this path.
        key = w, h, light
        if getattr(c, "field_key", None) != key:
            yy, xx = np.mgrid[-1:1:180j, -1:1:300j]
            ax, ay = xx * w / 2, yy * h / 2
            dx = np.abs(ax) - min(w * 0.42, 188) + 28
            dy = np.abs(ay) - min(h * 0.45, 119) + 28
            sd = (
                np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
                + np.minimum(np.maximum(dx, dy), 0)
                - 28
            )
            bend = 1 - 0.12 * np.exp(-np.abs(sd) * 0.10)
            u, v = xx * bend, yy * bend
            tint = np.exp(-((u + 0.63) ** 2 + (v + 0.55) ** 2) * 2)
            glow = np.exp(-((u - 0.66) ** 2 + (v - 0.62) ** 2) * 2.2)
            a = (
                np.array(rgb(INK))
                + tint[:, :, None] * ([0, -8, -49] if light else [74, 42, 4])
                + glow[:, :, None] * ([0, -34, -19] if light else [68, 15, 28])
            )
            a += (
                (sd < 0) * (12 if light else 11)
                + np.exp(-np.abs(sd) * 0.7) * 64 * (1 - yy * 0.6)
            )[:, :, None]
            a = cv.resize(
                a.clip(0, 255).astype("uint8"), (w, h), interpolation=cv.INTER_LINEAR
            )
            c.field = tk.PhotoImage(
                master=c, data=cv.imencode(".ppm", a)[1].tobytes(), format="PPM"
            )
            c.field_key = key
        c.create_image(x, y, image=c.field)
    if h >= 180:
        for a in (-1, 1):
            for b in (-1, 1):
                px, py = x + a * 21, y - 65 + b * 21
                c.create_line(
                    px - a * 12,
                    py,
                    px,
                    py,
                    px,
                    py - b * 12,
                    width=3,
                    fill=BLUE,
                    capstyle="round",
                )
        c.create_oval(x - 8, y - 73, x + 8, y - 57, width=3, outline=BLUE)
    c.create_text(x, y - 10, text="导入一段视频", font=face(21, True), fill=FG)
    c.create_text(
        x, y + 21, text="选择本地视频，或打开已保存的项目", font=face(13), fill=DIM
    )
    c.delete("import_action")
    rounded(c, x - 72, y + 47, 144, 42, 21, ACC, tags="import_action")
    c.create_image(
        x - 39,
        y + 68,
        image=symbol(c, "plus", "#ffffff", ACC, 18),
        tags="import_action",
    )
    c.create_text(
        x + 11,
        y + 68,
        text="导入视频",
        font=face(15, True),
        fill="#ffffff",
        tags="import_action",
    )
    c.tag_bind("import_action", "<Button-1>", lambda e: app.load())
    c.tag_bind("import_action", "<Enter>", lambda e: c.configure(cursor="hand2"))
    c.tag_bind("import_action", "<Leave>", lambda e: c.configure(cursor=""))


def timeline_tools(app, r):
    top = row(r, 48, PANEL, side="bottom", pady=(8, 0))
    top.configure(padx=12)
    music_menu = tk.Menu(top, tearoff=0, bg=PANEL, fg=FG, activebackground=ACC)
    for label, command in [
        ("选择音乐文件", app.music),
        ("内置节拍  ·  120 BPM", lambda: app.set_music(rhythm.DEMO)),
        ("使用原声", lambda: app.set_music("")),
    ]:
        music_menu.add_command(label=label, command=command)

    def choose_music():
        music_menu.tk_popup(
            music.winfo_rootx(), music.winfo_rooty() + music.winfo_height()
        )

    choices = tk.Menu(top, tearoff=0, bg=PANEL, fg=FG)
    app.lane_options = {}
    for key, title in (
        ("show_beats", "显示音乐卡点轨道"),
        ("show_speed", "显示曲线变速轨道"),
        ("beats_on", "启用配乐与卡点"),
        ("speed_on", "启用曲线变速"),
    ):
        if key == "beats_on":
            choices.add_separator()
        value = app.lane_options[key] = tk.BooleanVar(value=True)
        choices.add_checkbutton(
            label=title, variable=value, command=lambda k=key: app.toggle_lane(k)
        )

    def show_options():
        choices.tk_popup(
            lanes.winfo_rootx(), lanes.winfo_rooty() + lanes.winfo_height()
        )

    lanes = action(top, "轨道 ▾", show_options, 74, kind="quiet", gap=4)
    app.optional_tools = {}
    for title, width, cmd, icon in [
        ("入点  [", 65, lambda: app.trim(True), None),
        ("出点  ]", 65, lambda: app.trim(False), None),
        ("全片", 54, lambda: app.trim(None), None),
        ("常速", 70, app.reset_speed, "repeat"),
        ("配乐", 84, choose_music, "music"),
        ("一键卡点", 96, app.align, "beats"),
    ]:
        control = action(
            top,
            title,
            cmd,
            width,
            icon=icon,
            gap=6,
            kind="accent" if title == "一键卡点" else "plain",
        )
        if title in ("配乐", "一键卡点", "常速"):
            app.optional_tools[title] = control
        if title == "配乐":
            music = control
    names = ["采样", "光流", "RIFE"]
    buttons = segments(
        top, names, lambda i: app.change_method(names[i]), 1, 181, "right"
    )
    app.method_buttons = dict(zip(names, buttons))
    text(top, "60 fps 补帧", DIM, 12, side="right").pack_configure(padx=10)
    app.dur_label = text(top, "", BLUE, 13, side="right")
    app.dur_label.pack_configure(padx=5)
