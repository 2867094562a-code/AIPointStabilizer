"""Opt-in controls for the LAN web and MCP service."""

import queue
import shutil
import threading
import tkinter as tk
import cv2 as cv
import desktop as ui
import lan


def qr_image(url):
    gray = cv.QRCodeEncoder_create().encode(url)
    gray = cv.copyMakeBorder(gray, 4, 4, 4, 4, cv.BORDER_CONSTANT, value=255)
    gray = cv.resize(gray, None, fx=4, fy=4, interpolation=cv.INTER_NEAREST)
    data = cv.imencode(".ppm", cv.cvtColor(gray, cv.COLOR_GRAY2BGR))[1]
    return tk.PhotoImage(data=data.tobytes(), format="PPM")


def open_panel(app, auto=False):
    if app.lan_window and app.lan_window.winfo_exists():
        app.lan_window.deiconify()
        app.lan_window.lift()
        return
    w = app.lan_window = ui.popup(app.r, bg=ui.BG)
    w.title("AI Point  ·  局域网与 MCP")
    w.resizable(False, False)
    w.transient(app.r)
    w.geometry(f"568x422+{app.r.winfo_rootx() + 55}+{app.r.winfo_rooty() + 52}")

    def row(height, **kw):
        return ui.row(w, height, padx=22, **kw)

    top = row(68)
    ui.text(top, "局域网主机", size=22, bold=True)
    toggle = ui.action(
        top, "检测网卡", lambda: switch(), 106, "right", height=36, kind="quiet"
    )
    line = row(45)
    ui.text(line, "共享网络    ", ui.DIM)
    choice = tk.StringVar(value="正在查找网卡…")
    menu = tk.OptionMenu(line, choice, "")
    menu.configure(
        bg=ui.GRAY,
        fg=ui.FG,
        font=ui.face(13),
        highlightthickness=0,
        relief="flat",
        bd=0,
        state="disabled",
        disabledforeground=ui.DIM,
    )
    menu["menu"].configure(bg=ui.PANEL, fg=ui.FG, font=ui.face(13), bd=0)
    menu.pack(side="left", expand=True, fill="x")
    state = ui.text(row(42), "服务未开启", ui.DIM, 14, True)
    card = row(177, bg=ui.PANEL)
    qr = tk.Label(
        card, text="开启后\n扫码访问", bg=ui.GRAY, fg=ui.DIM, font=ui.face(14)
    )
    qr.place(x=13, y=12, width=152, height=152)

    def entry(name, y):
        label = tk.Label(card, bg=ui.PANEL, fg=ui.FG, font=ui.face(14, True))
        label.place(x=178, y=y + 25)

        def copy():
            value = label.cget("text")
            if value.startswith("http"):
                w.clipboard_clear()
                w.clipboard_append(value)
                app.note("已复制 " + name)
                button.set(caption="已复制")
                w.after(1400, lambda: button.set(caption="复制"))

        tk.Label(card, text=name, fg=ui.DIM, bg=ui.PANEL, font=ui.face()).place(
            x=178, y=y
        )
        button = ui.Action(card, "复制", copy, 64, kind="accent")
        button.place(x=447, y=y + 19)
        return label

    web = entry("浏览器访问", 20)
    mcp = entry("AI 助手  ·  MCP", 97)
    ui.text(
        row(34, pady=(11, 0)),
        "同一子网的所有设备均可使用，无需配对。HTTP 明文传输，请只在可信网络开启。",
        ui.DIM,
        12,
    )
    ui.text(
        row(26),
        "关闭此面板会继续共享。停止服务或退出程序将取消任务并清理临时文件。",
        ui.DIM,
        12,
    )
    addresses = {}
    result = queue.Queue()

    def discover():
        try:
            result.put(lan.interfaces())
        except Exception:
            result.put({})

    def scan():
        toggle.set(caption="检测网卡", style="quiet")
        addresses.clear()
        threading.Thread(target=discover, daemon=True).start()
        w.after(100, loaded)

    def loaded():
        nonlocal auto
        if result.empty():
            w.after(100, loaded)
            return
        addresses.update(result.get())
        menu["menu"].delete(0, "end")
        for label in addresses:
            menu["menu"].add_command(label=label, command=tk._setit(choice, label))
        if not addresses:
            state.config(text="找不到可用网卡，请连接局域网后重试")
            choice.set("暂无网卡")
            toggle.set(caption="重新检测")
            return
        choice.set(next(iter(addresses)))
        reset()
        if auto:
            auto = False
            switch()

    def reset():
        toggle.set(caption="开启服务", style="primary")
        menu.config(state="normal")
        state.config(text="服务未开启", fg=ui.DIM)
        web.config(text="—")
        mcp.config(text="—")
        qr.config(image="", bg=ui.GRAY)

    def switch():
        if app.lan_host:
            app.lan_host.stop()
            toggle.set(caption="正在停止", style="quiet")
            return
        if not addresses:
            if toggle.caption == "重新检测":
                scan()
            return
        if not all(shutil.which(x) for x in ("ffmpeg", "ffprobe")):
            state.config(text="请将 FFmpeg 和 ffprobe 加到 PATH 后重试", fg=ui.GOLD)
            return
        try:
            host = lan.Host(addresses[choice.get()])
        except OSError:
            state.config(
                text=f"无法监听此地址，请检查网卡和端口 {lan.PORT}", fg=ui.GOLD
            )
            return
        app.lan_host = host
        app.lan_btn.set(style="accent", caption="● 局域网")
        app.network_label.config(text="●   共享中")

        def watch():
            if not host.done.is_set():
                app.r.after(500, watch)
                return
            app.lan_btn.set(style="link", caption="局域网")
            app.network_label.config(text="●   本地模式")
            app.lan_host = None
            if app.lan_window and app.lan_window.winfo_exists():
                if app.lan_window == w:
                    reset()
                else:
                    app.lan_window.destroy()
                    open_panel(app)

        app.r.after(500, watch)
        display(host)

    def display(host):
        menu.config(state="disabled")
        toggle.set(caption="停止服务", style="cancel")
        web.config(text=host.url + "/")
        mcp.config(text=host.url + "/mcp")

        def tick():
            if app.lan_host is not host:
                return
            with host.jobs.lock:
                active = sum(
                    a.state in ("preparing", "tracking", "rendering", "queued")
                    for a in host.jobs.items.values()
                )
            state.config(
                text="正在停止服务…"
                if host.stopping.is_set()
                else f"●  正在共享    {host.subnet}     ·     处理及排队 {active} 项",
                fg=ui.GREEN,
            )
            w.after(800, tick)

        tick()
        try:
            if not hasattr(qr, "image"):
                qr.bind(
                    "<Destroy>", lambda e: setattr(e.widget, "image", None), add=True
                )
            qr.image = qr_image(host.url + "/")
            qr.config(image=qr.image, bg="white")
        except (cv.error, tk.TclError, AttributeError):
            qr.config(text="请使用右侧地址")

    if app.lan_host:
        choice.set(app.lan_host.authority.split(":")[0])
        display(app.lan_host)
    else:
        reset()
        scan()
        menu.config(state="disabled")
        toggle.set(caption="检测网卡", style="quiet")
