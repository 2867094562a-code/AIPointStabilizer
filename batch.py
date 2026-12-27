"""Lightweight in-memory per-clip decisions. No decoded videos in the batch list."""

import projects
import math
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
    if d["mode"] == 2 and len(d["points"]) < 2:
        return "多点至少选两个点"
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


def apply_stabilization(clips, preset=None):
    """Apply one preset or recommend per analyzed cut without losing corrections."""
    from presets import PROFILES
    from stabilize import recommend

    applied = {}
    for d in clips:
        name = preset
        if name is not None and (d["mode"] == 4) != (name in ("商品环绕", "盒装防抖")):
            continue
        if name is None:
            if not current(d):
                continue
            lo, hi = bounds(d)
            keys = valid_keys(d["keys"], d["anchor"], lo, hi)
            rows = adjust(d["rows"], d["size"], keys, d["anchor"], lo, hi)
            name, _ = recommend(
                rows[lo:hi], d["size"], d["fps"], product=d["mode"] == 4
            )
            if not name:
                continue
        d["profile"] = name
        d["settings"].update(
            dict(
                zip(
                    ("strength", "smooth", "keep", "zoom", "lock", "rotate", "scale"),
                    PROFILES[name],
                )
            )
        )
        d["settings"].update(lock=bool(d["mode"]) or PROFILES[name][4], crop=True)
        if name == "手持轻稳" and d["mode"] == 3:
            d["settings"]["scale"] = True
        applied[name] = applied.get(name, 0) + 1
    return applied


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
        parent=a.r,
        defaultextension=projects.EXT,
        title="保存整批工程 · 限本机当前 Windows 账户",
        filetypes=[("AI Point 工程", "*.aipoint")],
    )
    if not path:
        return
    remember(a)
    project = dict(version=1, active=a.path, clips=[a.clips[p] for p in a.paths])
    try:
        projects.write(path, project)
        a.note(
            f"已保存 {len(a.paths)} 条素材 · 仅本机当前 Windows 账户可打开，请保留原片及配乐"
        )
    except Exception as ex:
        mb.showerror("无法保存工程", str(ex), parent=a.r)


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
        and all(math.isfinite(x) and 0.5 <= x <= 2 for x in cut["speeds"])
        and d["mode"] in range(len(MODES))
        and d["width"] in QUALITY
        and 0 <= d["anchor"] < n
        and set(d["settings"]) == set(settings)
        and all(len(p) == 2 and all(0 <= v <= 1 for v in p) for p in d["points"])
        and (
            "pre_beat" not in cut
            or (
                len(cut["pre_beat"]) == 5
                and all(0.5 <= v <= 2 for v in cut["pre_beat"])
            )
        )
        and (
            d["box"] is None
            or (
                len(d["box"]) == 4
                and min(d["box"]) >= 0
                and min(d["box"][2:]) > 0
                and all(d["box"][k] + d["box"][k + 2] <= 1.00001 for k in [0, 1])
            )
        )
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
        if not head < cut.get("hero", head) < end:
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
            a.jobs.put(
                ("batch_title", f"{index + 1}/{len(items)} · {Path(path).name[:22]}")
            )
            result = track_one(d, lambda v: progress((index + v) / len(items)))
            if result[-1]:
                failures.append(Path(path).name + " · " + result[-1])
            a.jobs.put(("clip_result", result))
        return failures

    def done(failures):
        a.note(
            f"批量分析完成 · 成功 {len(items) - len(failures)} 条，失败 {len(failures)} 条"
        )
        if failures:
            mb.showwarning("未完成的素材", "\n".join(failures), parent=a.r)

    a.job(work, done)


def track_one(d, progress):
    span = bounds(d)
    output = None
    error = ""
    try:
        output = engine.track(
            d["path"],
            d["points"],
            d["box"],
            progress,
            width=d["width"],
            product=d["mode"] == 4,
            anchor=d["anchor"],
            span=span,
        )
    except InterruptedError:
        raise
    except Exception as ex:
        error = str(ex)[:110] or "跟踪失败"
    return d["path"], span, d["width"], output, error


def end_guide(a):
    a.box_queue = []
    a.box_next.pack_forget()
    a.batch_button.set(caption="批量稳定")
    a.batch_button.config(width=209)


def guide(a, window):
    # Explicit conversion. Do not silently discard any analysed point/global work.
    todo = [
        p for p in a.paths if a.clips[p]["mode"] not in (3, 4) or problem(a.clips[p])
    ]
    if not todo:
        mb.showinfo(
            "框选完成",
            "全部素材已有选框。双击可重新调整，或直接稳定并导出。",
            parent=window,
        )
        return
    if any(problem(a.clips[p]) == "片段太短" for p in todo):
        mb.showwarning("无法框选", "请先调整过短的片段", parent=window)
        return
    if any(
        a.clips[p]["mode"] in (1, 2) or a.clips[p]["rows"] is not None for p in todo
    ):
        if not mb.askyesno(
            "切换到框选",
            f"将重置 {len(todo)} 条待框选素材的旧目标、轨迹和手动修正。已有效框选的素材不变。继续吗？",
            parent=window,
        ):
            return
    for p in todo:
        d = a.clips[p]
        mode = 4 if d["mode"] == 4 else 3
        d.update(
            mode=mode,
            points=[],
            box=None,
            anchor=bounds(d)[0],
            rows=None,
            keys={},
            subject="",
            span=None,
            size=None,
            used=None,
            error="",
        )
        if mode == 3 and d["profile"] not in ("云台步行", "推拉防抖", "急抖修复"):
            d["profile"] = "自定义"
        d["settings"].update(lock=True, scale=d["profile"] != "急抖修复")
        a.failures.pop(p, None)
    if a.path in todo:
        restore(a, a.clips[a.path])
    window.destroy()
    a.box_queue = todo
    a.box_total = len(todo)
    a.batch_button.config(width=58)
    a.batch_button.set(caption="返回")
    a.box_next.pack(side="right", padx=2)
    advance_guide(a, first=True)


def advance_guide(a, first=False):
    if a.busy or not a.box_queue:
        return
    remember(a)
    if not first and a.path == a.box_queue[0]:
        if a.mode not in (3, 4) or problem(a.clips[a.path]):
            a.note("请在保留段内完成框选，再点下一条")
            return
        a.box_queue.pop(0)
    if not a.box_queue:
        panel(a)
        return
    p = a.box_queue[0]
    if p != a.path and not a.load(p):
        end_guide(a)
        return
    a.seek_in()
    a.show(0)
    a.box_next.set(caption="保存并下一条" if len(a.box_queue) > 1 else "完成框选")
    a.note(
        f"框选 {a.box_total - len(a.box_queue) + 1}/{a.box_total} · 已定位入点，可在保留段任意帧拖框"
    )


def panel(a):
    if a.busy:
        return
    if not a.path:
        a.load()
        return
    a.stop()
    end_guide(a)
    remember(a)
    w = ui.popup(a.r, bg=ui.BG)
    w.title("批量稳定")
    w.transient(a.r)
    w.grab_set()
    w.geometry("820x510")
    w.minsize(800, 440)

    def row(h):
        return ui.row(w, h, padx=20)

    header = row(58)
    ui.text(header, "批量稳定", size=20, bold=True)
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
        "① 统一裁剪　　② 逐条框选，或双击单独设置跟踪方式　　③ 稳定并导出",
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
        keep = listing.curselection() or (a.paths.index(a.path),)
        listing.delete(0, "end")
        for i, p in enumerate(a.paths):
            d = a.clips[p]
            cut = d["cut"]
            name = Path(p).name
            if len(name) > 19:
                name = name[:9] + "…" + name[-8:]
            listing.insert(
                "end",
                f"{i + 1:02}    {name}      {cut['start']:.2f} – {cut['end']:.2f} s      {MODES[d['mode']]}   {d['profile']}   {QUALITY[d['width']]}   {status(d)}",
            )
            if problem(d) or d.get("error"):
                listing.itemconfig(i, fg=ui.GOLD)
            elif current(d):
                listing.itemconfig(i, fg=ui.GREEN)
        for i in keep:
            listing.selection_set(i)
        listing.see(keep[0])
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
            if not a.load(d["path"]):
                return
        a.seek_in()
        a.show(0)
        a.note("定位到片段入点 · 选择跟踪方式，完成标记后切换下一条")

    def start(all_items, export=False):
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
        if export:
            import delivery

            delivery.dialog(a, items, batch_mode=True, parent=w)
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

    def apply_modes(preset=None):
        counts = apply_stabilization((a.clips[p] for p in a.paths), preset)
        if counts:
            restore(a, a.clips[a.path])
            refresh()
        result = " · ".join(f"{key} {n} 条" for key, n in counts.items())
        skipped = len(a.paths) - sum(counts.values())
        if not result:
            result = "请先分析并检查跟踪质量，选用与跟踪方式匹配的预设"
        msg.config(text=result + (f" · 跳过 {skipped} 条" if skipped else ""))

    modes = tk.Menu(w, tearoff=False, bg=ui.PANEL, fg=ui.FG)
    modes.add_command(label="按已分析轨迹逐条推荐并应用", command=apply_modes)
    modes.add_separator()
    for name in ("云台步行", "急抖修复", "推拉防抖", "步行强稳", "横移跟拍"):
        modes.add_command(
            label="整批" + name, command=lambda name=name: apply_modes(name)
        )

    ui.action(ops, "逐条框选", lambda: guide(a, w), 112, kind="accent")
    ui.action(
        ops,
        "整批防抖 ▾",
        lambda: modes.tk_popup(w.winfo_pointerx(), w.winfo_pointery()),
        116,
        kind="quiet",
        tip="全部分析后可逐条推荐，或统一设置非商品模式的防抖参数",
    )
    ui.action(ops, "全部分析", lambda: start(True), 96, kind="quiet")
    ui.action(ops, "分析选中", lambda: start(False), 96, kind="quiet")
    ui.action(
        ops, "全部稳定并导出", lambda: start(True, True), 150, "right", kind="primary"
    )
    ui.action(ops, "导出选中", lambda: start(False, True), 100, "right", kind="quiet")
    listing.bind("<Double-Button-1>", edit)
    refresh()
