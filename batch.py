"""Lightweight in-memory per-clip decisions. No decoded videos in the batch list."""

import json
import math
import tempfile
import tkinter as tk
from copy import deepcopy
from pathlib import Path
from tkinter import filedialog as fd
from tkinter import messagebox as mb

import cv2 as cv
import numpy as np

import desktop as ui
import engine

MODES = ("全局", "单点", "多点", "AI 框", "商品")
QUALITY = {480: "快速代理 480", 800: "标准 800", 1280: "精细 1280"}


def bounds(d):
    return engine.interval(d["cut"], d["n"], d["fps"])


def problem(d):
    start, end = bounds(d)
    if end - start < 2:
        return "片段太短"
    if d["mode"] and not (d["points"] if d["mode"] in (1, 2) else d["box"]):
        return "待选目标"
    if d["mode"] and not start <= d["anchor"] < end:
        return "目标在片段外"
    return ""


def issue(d):
    invalid = problem(d)
    if invalid:
        return invalid
    if d.get("error"):
        return "上次分析失败"
    if d["rows"] is None:
        return "待分析"
    if tuple(d["span"] or (0, d["n"])) != bounds(d):
        return "裁剪范围已改变"
    if d["used"] != d["width"]:
        return "代理尺寸已改变"
    return ""


def current(d):
    return not issue(d)


def state(a, cut=None):
    return dict(
        n=a.n,
        fps=a.fps,
        mode=a.mode,
        anchor=a.anchor,
        points=a.points,
        box=a.box,
        cut=cut if cut is not None else a.cut,
        rows=a.rows,
        width=a.quality.get(),
        used=a.used,
        span=a.span,
        error=a.failures.get(a.path, ""),
    )


def valid_keys(keys, anchor, lo, hi):
    if not lo <= anchor < hi:
        return {}
    return {
        i: p
        for i, p in keys.items()
        if i != anchor and lo <= i < hi and len(p) == 2 and all(0 <= v <= 1 for v in p)
    }


def adjust(rows, size, keys, anchor, lo, hi):
    adjusted = rows.copy()
    if not keys:
        return adjusted
    ids = sorted([*keys, anchor])
    delta = np.array(
        [
            np.array(keys[i]) * size - rows[i, :2] if i != anchor else np.zeros(2)
            for i in ids
        ]
    )
    for j in range(2):
        adjusted[lo:hi, j] += np.interp(np.arange(lo, hi), ids, delta[:, j])
    adjusted[list(keys), 4] = 1
    return adjusted


def remember(a):
    if not a.path:
        return
    d = state(a)
    d.update(
        path=a.path,
        cut=deepcopy(a.cut),
        points=deepcopy(a.points),
        box=deepcopy(a.box),
        subject=getattr(a, "subject", ""),
        profile=a.profile.get(),
        keys=deepcopy(a.keys),
        settings={k: v.get() for k, v in a.v.items()},
        size=getattr(a, "size", None),
    )
    a.clips[a.path] = d


def save_project(a):
    if a.busy or not a.path:
        return
    path = fd.asksaveasfilename(
        parent=a.r, defaultextension=".apsbatch", filetypes=[("整批工程", "*.apsbatch")]
    )
    if not path:
        return
    remember(a)
    project = dict(version=1, active=a.path, clips=[a.clips[p] for p in a.paths])
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf8", dir=Path(path).parent, delete=False
        ) as f:
            tmp = Path(f.name)
            json.dump(
                project,
                f,
                ensure_ascii=False,
                allow_nan=False,
                default=lambda x: x.tolist(),
            )
        tmp.replace(path)
        a.note(f"已保存整批工程 · {len(a.paths)} 条素材")
    except Exception as ex:
        mb.showerror("无法保存工程", str(ex), parent=a.r)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def thumbnail(path, w, h):
    cap = cv.VideoCapture(path)
    try:
        pic = cap.read()[1]
        if pic is None:
            raise ValueError("无法读取视频 · " + Path(path).name)
        k = min(68 / w, 64 / h)
        return cv.resize(pic, (max(1, round(w * k)), max(1, round(h * k))))
    finally:
        cap.release()


def validate(d, settings):
    path = Path(d["path"])
    if not path.is_file():
        raise ValueError("找不到原视频 · " + path.name)
    n, fps, w, h = engine.probe(str(path))
    if n != d["n"] or abs(fps - d["fps"]) >= 0.001:
        raise ValueError("原视频已改变 · " + path.name)
    cut = d["cut"]
    if not (
        0 <= cut["start"] < cut["end"] <= n / fps + 0.001
        and len(cut["speeds"]) == 5
        and all(math.isfinite(x) and x > 0 for x in cut["speeds"])
        and d["mode"] in range(len(MODES))
        and d["width"] in QUALITY
        and 0 <= d["anchor"] < n
        and set(d["settings"]) == set(settings)
        and all(len(p) == 2 for p in d["points"])
        and (d["box"] is None or len(d["box"]) == 4)
    ):
        raise ValueError("工程参数无效 · " + path.name)
    d.setdefault("profile", "自定义")
    d["keys"] = {int(k): p for k, p in d["keys"].items()}
    if d["rows"] is not None:
        rows = np.asarray(d["rows"], dtype=float)
        lo, hi = d["span"] or (0, n)
        if not (
            rows.shape in ((n, 5), (n, 7))
            and np.isfinite(rows).all()
            and 0 <= lo < hi <= n
            and d["used"] in QUALITY
            and len(d["size"]) == 2
            and min(d["size"]) > 0
        ):
            raise ValueError("轨迹数据无效 · " + path.name)
        d["rows"] = rows
        d["keys"] = valid_keys(d["keys"], d["anchor"], lo, hi)
    return w, h, thumbnail(str(path), w, h)


def open_project(a, data):
    from studio import photo, stamp

    active = data["active"]
    items = {d["path"]: d for d in data["clips"]}
    if data["version"] != 1 or active not in items or len(items) != len(data["clips"]):
        raise ValueError("整批工程格式无效")
    if a.paths and not mb.askyesno(
        "打开整批工程", "将替换当前素材库，未保存的修改会丢失。继续吗？", parent=a.r
    ):
        return
    settings = list(a.v)

    def work(progress):
        cards = {}
        for i, (p, d) in enumerate(items.items()):
            cards[p] = validate(d, settings)
            progress((i + 1) / len(items))
        return cards

    def done(cards):
        thumbs = {
            p: (photo(card), f"{w} × {h}", stamp(items[p]["n"] / items[p]["fps"]))
            for p, (w, h, card) in cards.items()
        }
        if not a.load(active, restore=False):
            return
        a.paths = list(items)
        a.thumbs = thumbs
        a.clips = items
        a.saved = {}
        a.failures = {p: d["error"] for p, d in items.items() if d.get("error")}
        restore(a, items[active])
        a.note(f"已恢复整批工程 · {len(items)} 条素材 · " + status(items[active]))

    a.job(work, done)


def restore(a, d):
    a.cut = deepcopy(d["cut"])
    a.clock_update()
    a.mode = d["mode"]
    for j, b in enumerate(a.modes):
        b.set(active=j == a.mode)
    a.profile.set(d["profile"])
    a.anchor = d["anchor"]
    a.quality.set(d["width"])
    a.points = deepcopy(d["points"])
    a.box = deepcopy(d["box"])
    a.subject = d.get("subject", "")
    a.invalidate()
    if d.get("error"):
        a.failures[a.path] = d["error"]
    for k, v in d["settings"].items():
        a.v[k].set(v)
        if k in a.labels:
            a.labels[k].config(text=f"{v}%")
    a.rows = d["rows"]
    a.size = d["size"]
    a.keys = deepcopy(d["keys"])
    a.span = d["span"]
    a.used = d["used"]
    a.update()
    a.show((3 if a.H > a.W else 2) if a.rows is not None else 0)
    a.goto(bounds(d)[0], exact=True)
    a.drawtime()
    a.refresh_library()
    a.note("已恢复素材 · " + status(d))


def status(d):
    return problem(d) or (
        "失败" if d.get("error") else "已分析" if current(d) else "待分析"
    )


def import_many(a, files):
    if a.busy:
        return
    files = list(dict.fromkeys(files))
    remember(a)

    def work(progress):
        ready = []
        bad = []
        for i, path in enumerate(files):
            progress(i / len(files))
            if path in a.clips:
                continue
            try:
                n, fps, w, h = engine.probe(path)
                card = thumbnail(path, w, h)
                ready.append((path, n, fps, w, h, card))
            except Exception:
                bad.append(Path(path).name)
        return ready, bad

    def done(result):
        from studio import photo, stamp

        ready, bad = result
        for path, n, fps, w, h, card in ready:
            a.paths.append(path)
            a.thumbs[path] = (photo(card), f"{w} × {h}", stamp(n / fps))
            a.clips[path] = dict(
                path=path,
                n=n,
                fps=fps,
                mode=0,
                profile="自定义",
                keys={},
                anchor=0,
                points=[],
                box=None,
                rows=None,
                size=None,
                settings={k: v.get() for k, v in a.v.items()},
                width=a.quality.get(),
                used=None,
                span=None,
                cut=dict(
                    start=0,
                    end=n / fps,
                    speeds=[1.0] * 5,
                    hero=n / fps / 2,
                    music="",
                    method="光流",
                    neural=False,
                    sound=True,
                    full=False,
                ),
            )
            a.clips[path]["settings"]["lock"] = False
        if bad:
            mb.showwarning("导入失败", "\n".join(bad), parent=a.r)
        if ready:
            a.load(ready[0][0])
        if a.paths:
            panel(a)

    a.job(work, done)


def set_trim(items, head, tail):
    if not all(math.isfinite(v) and v >= 0 for v in (head, tail)):
        raise ValueError("请填写非负的秒数")
    for d in items:
        if d["n"] / d["fps"] - head - tail < max(0.2, 2 / d["fps"]):
            raise ValueError(Path(d["path"]).name + " 保留时间太短，未更改任何素材")
    for d in items:
        cut = d["cut"]
        end = d["n"] / d["fps"] - tail
        cut.update(start=head, end=end)
        if not head < cut["hero"] < end:
            cut["hero"] = (head + end) / 2


def finished(a, result):
    path, span, quality, output, error = result
    d = a.clips[path]
    a.failures[path] = d["error"] = error
    if output:
        rows, size = output
        d.update(rows=rows, size=size, span=span, used=quality)
        d["keys"] = valid_keys(d["keys"], d["anchor"], *span)
        if a.path == path:
            a.keys = deepcopy(d["keys"])
            a.rows, a.size = output
            a.span, a.used = span, quality
            a.update()
            a.drawtime()
            a.show(3 if a.H > a.W else 2)
    a.refresh_library()


def analyze(a, items):
    if a.busy or not items:
        return

    def work(progress):
        failures = []
        for index, d in enumerate(items):
            progress(index / len(items))
            path = d["path"]
            span = bounds(d)
            a.jobs.put(
                ("batch_title", f"{index + 1}/{len(items)} · {Path(path).name[:22]}")
            )
            error = ""
            output = None
            try:
                output = engine.track(
                    path,
                    d["points"],
                    d["box"],
                    lambda v: progress((index + v) / len(items)),
                    width=d["width"],
                    product=d["mode"] == 4,
                    anchor=d["anchor"],
                    span=span,
                )
            except InterruptedError:
                raise
            except Exception as ex:
                error = str(ex)[:100]
                failures.append(Path(path).name + " · " + error)
            a.jobs.put(("clip_result", (path, span, d["width"], output, error)))
        return failures

    def done(failures):
        a.note(
            f"批量分析完成 · 成功 {len(items) - len(failures)} 条，失败 {len(failures)} 条"
        )
        if failures:
            mb.showwarning("未完成的素材", "\n".join(failures), parent=a.r)

    a.job(work, done)


def panel(a):
    if a.busy:
        return
    if not a.path:
        a.load()
        return
    a.stop()
    remember(a)
    w = ui.popup(a.r, bg=ui.BG)
    w.title("批量分析")
    w.transient(a.r)
    w.grab_set()
    w.geometry("730x480")
    w.minsize(690, 410)

    def row(h):
        return ui.row(w, h, padx=20)

    header = row(58)
    ui.text(header, "批量分析", size=20, bold=True)
    ui.action(
        header,
        "＋ 导入素材",
        lambda: (w.destroy(), a.load()),
        110,
        "right",
        kind="accent",
    )
    ui.text(
        row(28),
        "先统一裁去片头和片尾，双击素材逐条选点。全局模式无需选点，同一素材可随时返回调整。",
        ui.DIM,
        13,
    )
    line = row(52)

    def entry(name):
        ui.text(line, name)
        v = tk.StringVar(value="0")
        tk.Entry(
            line,
            width=6,
            bd=5,
            relief="flat",
            justify="center",
            textvariable=v,
            bg=ui.GRAY,
            fg=ui.FG,
            insertbackground=ui.FG,
        ).pack(side="left", padx=8)
        return v

    head = entry("去头 / 秒")
    tail = entry("去尾 / 秒")
    frame = tk.Frame(w, bg=ui.PANEL)
    frame.pack(fill="both", expand=True, padx=20)
    scroll = tk.Scrollbar(frame)
    scroll.pack(fill="y", side="right")
    listing = tk.Listbox(
        frame,
        selectmode="extended",
        activestyle="none",
        exportselection=False,
        yscrollcommand=scroll.set,
        bg=ui.PANEL,
        fg=ui.FG,
        selectbackground=ui.TINT,
        selectforeground=ui.BLUE,
        font=ui.face(14),
        bd=8,
        highlightthickness=0,
        relief="flat",
    )
    listing.pack(fill="both", expand=True)
    scroll.configure(command=listing.yview)
    footer = row(38)
    msg = ui.text(footer, "", ui.DIM, 12)
    ops = row(58)

    def refresh():
        listing.delete(0, "end")
        for i, p in enumerate(a.paths):
            d = a.clips[p]
            cut = d["cut"]
            name = Path(p).name
            if len(name) > 19:
                name = name[:9] + "…" + name[-8:]
            listing.insert(
                "end",
                f"{i + 1:02}    {name}      {cut['start']:.2f} – {cut['end']:.2f} s      {MODES[d['mode']]}      {QUALITY[d['width']]}      {status(d)}",
            )
            if problem(d) or d.get("error"):
                listing.itemconfig(i, fg=ui.GOLD)
            elif current(d):
                listing.itemconfig(i, fg=ui.GREEN)
        listing.selection_set(a.paths.index(a.path))
        listing.see(a.paths.index(a.path))
        msg.config(
            text=f"{len(a.paths)} 条素材   ·   按 Ctrl 多选，统一裁剪以原片为准。分析结果保留在素材库，退出前请保存工程。"
        )

    def selected():
        return [a.clips[a.paths[i]] for i in listing.curselection()]

    def trim(all_items):
        items = [a.clips[p] for p in a.paths] if all_items else selected()
        try:
            set_trim(items, float(head.get()), float(tail.get()))
        except ValueError as ex:
            msg.config(text=str(ex))
            return
        if any(d["path"] == a.path for d in items):
            a.cut = deepcopy(a.clips[a.path]["cut"])
            a.retime_now()
            a.seek_in()
            a.drawtime()
        a.refresh_library()
        refresh()

    def edit(*args):
        if not selected():
            return
        d = selected()[0]
        w.destroy()
        if d["path"] != a.path:
            a.load(d["path"])
        a.seek_in()
        a.show(0)
        a.note("定位到片段入点 · 选择跟踪方式，完成标记后切换下一条")

    def start(all_items):
        items = [a.clips[p] for p in a.paths] if all_items else selected()
        if not items:
            return
        for d in items:
            if problem(d):
                i = a.paths.index(d["path"])
                listing.selection_clear(0, "end")
                listing.selection_set(i)
                listing.see(i)
                msg.config(text=f"第 {i + 1} 条 · {problem(d)}，请双击该素材调整。")
                return
        todo = [d for d in items if not current(d) or d.get("error")]
        if not todo:
            if not mb.askyesno(
                "重新分析", "选中素材已全部分析，是否重新计算？", parent=w
            ):
                return
            todo = items
        w.destroy()
        analyze(a, todo)

    def apply_quality(width):
        for d in selected() or []:
            d["width"] = width
            if d["path"] == a.path:
                a.quality.set(width)
        refresh()

    ui.action(line, "裁剪选中", lambda: trim(False), 94, kind="quiet")
    ui.action(line, "裁剪全部", lambda: trim(True), 94, kind="accent")
    menu = tk.Menu(w, tearoff=False, bg=ui.PANEL, fg=ui.FG)
    for k, v in QUALITY.items():
        menu.add_command(label=v, command=lambda k=k: apply_quality(k))
    ui.action(
        line,
        "选中画质 ▾",
        lambda: menu.tk_popup(w.winfo_pointerx(), w.winfo_pointery()),
        110,
        "right",
        kind="quiet",
    )
    ui.action(ops, "定位选点", edit, 106, kind="accent")
    ui.action(ops, "全部分析", lambda: start(True), 128, "right", kind="primary")
    ui.action(ops, "分析选中", lambda: start(False), 108, "right", kind="quiet")
    listing.bind("<Double-Button-1>", edit)
    refresh()
