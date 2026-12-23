"""Serial timeline export. All Tk interaction stays outside of process()."""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog as fd, messagebox as mb, ttk
import numpy as np

import batch
import desktop as ui
import engine
import exchange
import formats
import retime


def directory(parent):
    base = "AI Point " + datetime.now().strftime("%Y%m%d-%H%M%S")
    for i in range(10000):
        dest = Path(parent) / (base if not i else f"{base}-{i}")
        try:
            dest.mkdir()
            return dest
        except FileExistsError:
            continue
    raise OSError("请另选文件夹")


def process(items, dest, preset, kind, stabilize, single, progress, notify):
    ext, video, _ = formats.FORMATS[preset]
    if kind and not video:
        raise ValueError("剪辑工程需要视频")
    folder = dest.parent if single else directory(dest)
    media = folder
    if kind:
        media = folder / "Media"
        media.mkdir()
    successes = []
    warnings = []
    failures = []
    for i, d in enumerate(items):
        name = Path(d["path"]).name
        title = f"{i + 1}/{len(items)} · {name[:22]}"
        notify(("batch_title", title))

        def step(v):
            progress((i + v) / len(items))

        step(0)
        try:
            n, fps, w, h = engine.probe(d["path"])
            if n != d["n"] or abs(fps - d["fps"]) >= 0.001:
                raise ValueError("原片已变化，请重新导入")
            c = retime.effective(d["cut"])
            span = batch.bounds(d)
            split = 0
            if video and stabilize:
                if batch.problem(d):
                    raise ValueError(batch.problem(d))
                if not batch.current(d):
                    split = 0.36
                    result = batch.track_one(d, lambda value: step(split * value))
                    notify(("clip_result", result))
                    if result[-1]:
                        raise ValueError(result[-1])
                    d.update(
                        rows=result[3][0],
                        size=result[3][1],
                        used=d["width"],
                        span=span,
                        error="",
                    )
                size = d["size"]
                keys = batch.valid_keys(d["keys"], d["anchor"], *span)
                rows = batch.adjust(d["rows"], size, keys, d["anchor"], *span)
                matrices, _ = engine.transforms(
                    rows,
                    size,
                    fps,
                    product=d["mode"] == 4,
                    profile=d["profile"],
                    anchor=d["anchor"],
                    span=span,
                    **d["settings"],
                )
                lo, hi = span
                weak = np.mean(rows[lo:hi, 4] < 0.35)
                if weak > 0.08:
                    warnings.append(f"{name} · {weak:.0%} 帧跟踪可信度低，请复核")
            else:
                size = [w, h]
                matrices = np.eye(3)[None, :2]
            filename = (
                f"{i + 1:03d}" + ("" if kind else "_" + Path(name).stem[:80]) + ext
            )
            out = dest if single else media / filename
            if not single and out.exists():
                raise ValueError("输出文件已存在")
            report = {}
            frames, _ = retime.render(
                d["path"],
                str(out),
                matrices,
                size,
                c["start"],
                c["end"],
                c["speeds"],
                lambda value: step(split + (1 - split) * value),
                0 if c.get("full") else 1920,
                c.get("sound", True),
                c.get("neural", False),
                c.get("music", ""),
                report,
                method=c.get("method"),
                preset=preset,
            )
            if report.get("reason"):
                warnings.append(name + " · " + report["reason"])
            if (
                kind
                and c.get("beats_on", True)
                and c.get("music")
                and c.get("hero") is not None
            ):
                dst, src = retime.clock(c["start"], c["end"], c["speeds"])
                report["marker"] = min(
                    frames - 1, round(60 * np.interp(c["hero"], src, dst))
                )
            successes.append(dict(file=out, frames=frames, **report))
        except InterruptedError:
            raise InterruptedError(f"已取消 · 已完成 {len(successes)} 条 · {folder}")
        except Exception as ex:
            failures.append(name + " · " + str(ex)[:190])
    if kind and successes:
        try:
            exchange.write(folder, successes, kind)
        except Exception as ex:
            failures.append("工程写入失败，成片已保留 · " + str(ex)[:140])
    return successes, failures, warnings, dest if single else folder


def dialog(a, items, *, edit_only=False, batch_mode=False, parent=None):
    if a.busy or not items:
        return
    a.stop()
    parent = parent or a.r
    win = ui.popup(parent, bg=ui.BG)
    win.title("导出")
    win.transient(parent)
    win.resizable(False, False)
    win.grab_set()

    def row(h):
        line = ui.row(win, h, padx=22)
        line.config(width=520)
        return line

    ui.text(row(58), f"导出  ·  {len(items)} 条素材", size=19, bold=True)
    ui.text(row(28), "成片格式", ui.DIM, 13)
    normal = "仅成片"
    codec = tk.StringVar(value=formats.DEFAULT)
    project = tk.StringVar(value=normal)

    def combo(options, var):
        field = ttk.Combobox(
            row(42),
            state="readonly",
            textvariable=var,
            values=options,
            font=ui.face(14),
        )
        field.pack(fill="x", expand=True, ipady=4)
        return field

    codecs = combo([formats.DEFAULT], codec)
    ui.text(row(28), "附带剪辑工程", ui.DIM, 13)
    projects = combo([normal, *exchange.TYPES], project)
    detail = ui.text(row(74), "", ui.DIM, 13, justify="left")

    actions = row(60)
    quick = ui.Action(
        actions,
        "剪映草稿目录…",
        lambda: submit(True),
        148,
        kind="accent",
        tip="在剪映本地草稿目录中选择保存位置，自动新建独立文件夹",
    )

    def explain(*_):
        video = formats.FORMATS[codec.get()][1]
        projects.config(state="readonly" if video else "disabled")
        if video and project.get() in exchange.TYPES[2:]:
            quick.pack(side="left", padx=2)
        else:
            quick.pack_forget()
        if not video:
            if project.get() != normal:
                project.set(normal)
            txt = "仅导出时间轴声音，沿用配乐或原声及已启用的变速。\n无需分析视频。"
        elif project.get() != normal:
            txt = "每条素材生成独立成片，可在外部重排和剪切。效果已合成。\nXML 需导入，JSX 需在 AE 运行。剪映可选左下角的草稿目录。"
        else:
            txt = (
                "仅剪辑，不做防抖。"
                if edit_only
                else "复用有效分析，自动补算缺失或过期的轨迹。"
            ) + "\n视频为 60 fps，插帧和音轨沿用每条素材的设置。"
        detail.config(text=txt)

    for v in [codec, project]:
        v.trace_add("write", explain)
    explain()

    def close():
        win.destroy()
        if parent != a.r:
            parent.grab_set()

    win.protocol("WM_DELETE_WINDOW", close)

    def submit(to_drafts=False):
        preset = codec.get()
        kind = "" if project.get() == normal else project.get()
        ext, video, _ = formats.FORMATS[preset]
        if (
            kind
            and preset != formats.DEFAULT
            and not mb.askyesno(
                "素材兼容性",
                "部分剪辑软件不支持此编码，建议用 MP4 · H.264。继续使用当前编码吗？",
                parent=win,
            )
        ):
            return
        stabilize = bool(video and not edit_only)
        for d in items:
            reason = batch.problem(d)
            if reason and (stabilize or reason == "片段太短"):
                mb.showwarning(
                    "请先调整素材", Path(d["path"]).name + " · " + reason, parent=win
                )
                return
        if stabilize and batch_mode:
            count = sum(d["mode"] == 0 for d in items)
            if count and not mb.askyesno(
                "确认跟踪方式",
                f"{count} 条素材是全局防抖，没有选框。继续按全局模式处理这些素材吗？",
                parent=win,
            ):
                return
        single = not batch_mode and not kind
        if single:
            path = fd.asksaveasfilename(
                parent=win,
                defaultextension=ext,
                initialfile=Path(items[0]["path"]).stem + "_AI" + ext,
                filetypes=[(preset, "*" + ext)],
            )
        elif to_drafts:
            drafts = exchange.draft_root()
            path = fd.askdirectory(
                parent=win,
                title="选择剪映本地草稿根目录 · 创建新草稿，重新打开剪映后查看",
                **({"initialdir": str(drafts)} if drafts else {}),
            )
        else:
            path = fd.askdirectory(parent=win, title="选择位置 · 自动新建导出文件夹")
        if not path:
            return
        if single:
            if Path(path).suffix.lower() != ext:
                mb.showwarning("扩展名不匹配", "请使用 " + ext, parent=win)
                return
            for d in a.clips.values():
                if any(
                    p and Path(p).resolve() == Path(path).resolve()
                    for p in (d["path"], d["cut"].get("music"))
                ):
                    mb.showwarning("请更换名称", "不能覆盖原片或配乐", parent=win)
                    return
        win.destroy()
        if parent != a.r:
            parent.destroy()
        snapshots = [
            {k: (v if k == "rows" else deepcopy(v)) for k, v in d.items()}
            for d in items
        ]

        def done(result):
            ok, bad, warnings, location = result
            msg = f"完成 {len(ok)} 条 · {preset}\n{location}"
            if bad or warnings:
                msg += "\n\n" + "\n".join((bad + warnings)[:10])
                mb.showwarning("导出结果", msg, parent=a.r)
            else:
                mb.showinfo("导出完成", msg, parent=a.r)
            a.note(
                f"导出完成 {len(ok)} 条 · 失败 {len(bad)} 项 · 提示 {len(warnings)} 条"
            )

        a.job(
            lambda p: process(
                snapshots, Path(path), preset, kind, stabilize, single, p, a.jobs.put
            ),
            done,
        )

    ui.action(actions, "选择位置并导出", submit, 160, "right", kind="primary")
    ui.action(actions, "取消", close, 84, "right", kind="quiet")
    # Query the installed FFmpeg outside the Tk thread.
    from threading import Thread
    from queue import Queue

    queue = Queue()

    def lookup():
        try:
            queue.put(formats.available())
        except Exception:
            queue.put([])

    def poll():
        if queue.empty():
            win.after(60, poll)
            return
        options = queue.get()
        if options:
            codecs.config(values=options)
            if codec.get() not in options:
                codec.set(options[0])
        else:
            detail.config(text="未检测到支持的编码器，请确认已安装完整版 FFmpeg。")

    Thread(target=lookup, daemon=True).start()
    win.after(50, poll)
