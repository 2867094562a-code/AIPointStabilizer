"""Single-interface LAN gateway. No shell, server file paths, upstream URLs or credentials in the API."""

import base64
import binascii
import io
import ipaddress
import json
import re
import socket
import subprocess
import threading
from http import HTTPStatus
from pathlib import Path
from waitress import create_server, wasyncore
from lanjobs import Queue, Problem, METHODS, SOUNDS, PROFILES, LIMIT, FLAGS

PORT = 8765
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
PRIVATE = tuple(
    ipaddress.ip_network(x) for x in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")
)
ASSETS = {"/": "index.html", "/app.js": "app.js", "/app.css": "app.css"}
MIME = {
    "html": "text/html; charset=utf-8",
    "js": "text/javascript; charset=utf-8",
    "css": "text/css; charset=utf-8",
}
JSON = "application/json; charset=utf-8"


def interfaces():
    """Use adapter prefixes rather than the system proxy or VPN default route."""
    script = """$ErrorActionPreference='Stop'
    [Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
    $gw=@(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Select-Object -ExpandProperty InterfaceIndex)
    Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred |
    Select-Object IPAddress,PrefixLength,InterfaceAlias,@{Name='gateway';Expression={$gw -contains $_.InterfaceIndex}} |
    ConvertTo-Json -Compress"""
    raw = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=15,
        creationflags=FLAGS,
        stderr=subprocess.DEVNULL,
    )
    rows = json.loads(raw.decode("utf-8-sig"))
    if isinstance(rows, dict):
        rows = [rows]
    result = {}
    for r in sorted(rows, key=lambda x: not x["gateway"]):
        ip = ipaddress.ip_interface(f"{r['IPAddress']}/{r['PrefixLength']}")
        if any(ip.network.subnet_of(n) for n in PRIVATE) and ip.network.prefixlen <= 30:
            result[f"{r['InterfaceAlias']}   ·   {ip.ip}"] = str(ip)
    return result


def tool(name, description, fields, required):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties=fields,
            required=required,
            additionalProperties=False,
        ),
    )


KEY = {
    "type": "string",
    "description": "本次上传返回的 id，或从 AI Point 网页复制的任务 ID",
}
NUM = {"type": "number", "minimum": 0, "maximum": 1}


def vector(n, element):
    return {"type": "array", "items": element, "minItems": n, "maxItems": n}


TOOLS = [
    tool(
        "video_upload",
        "上传本地 MP4/MOV 的标准 Base64 分块，每块最多 2 MiB。首块省略 id，后续传 id 与已上传字节数 offset。最后一块 final=true。大文件推荐直接向 /api/videos POST 视频二进制流或在网页先上传。",
        {
            "data": {"type": "string", "maxLength": 2796204},
            "id": KEY,
            "offset": {"type": "integer", "minimum": 0},
            "final": {"type": "boolean"},
        },
        ["data", "final"],
    ),
    tool(
        "video_status",
        "查询上传、排队、进度和成片下载链接。等到 ready 后再开始处理，done 后取 download。",
        {"id": KEY},
        ["id"],
    ),
    tool(
        "video_frame",
        "查看指定帧 JPEG。anchor 为从 0 开始的帧号，跟踪时传同一帧号。",
        {"id": KEY, "anchor": {"type": "integer", "minimum": 0}},
        ["id"],
    ),
    tool(
        "video_stabilize",
        "在主机上稳定并导出 60 fps MP4。每个 id 可提交一次。商品预设必须传 box=[左、上、宽、高]，归一化为 0 到 1。可选 points 为单点或多点，与 box 互斥。起止时间单位为秒。",
        {
            "id": KEY,
            "anchor": {"type": "integer", "minimum": 0},
            "width": {
                "type": "integer",
                "enum": [480, 800, 1280],
                "description": "480 临时代理，800 标准，1280 精细",
            },
            "profile": {"type": "string", "enum": list(PROFILES)},
            "method": {"type": "string", "enum": list(METHODS)},
            "strength": {"type": "integer", "minimum": 0, "maximum": 100},
            "speeds": vector(5, {"type": "number", "minimum": 0.5, "maximum": 2}),
            "start": {"type": "number", "minimum": 0},
            "end": {"type": "number", "minimum": 0},
            "box": vector(4, NUM),
            "points": {"type": "array", "maxItems": 10, "items": vector(2, NUM)},
            "sound": {"type": "string", "enum": list(SOUNDS)},
        },
        ["id"],
    ),
    tool("video_cancel", "停止指定任务，不影响其他素材。", {"id": KEY}, ["id"]),
    tool(
        "video_delete",
        "删除指定任务及主机上的临时副本。运行中先取消，停止后再删。",
        {"id": KEY},
        ["id"],
    ),
]


def dumps(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def call(jobs, url, ip, name, args):
    if not isinstance(args, dict):
        raise Problem("工具参数应为对象")
    spec = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
    if (
        not spec
        or set(args) - spec["properties"].keys()
        or not set(spec["required"]) <= args.keys()
    ):
        raise Problem("工具名或参数不正确")
    args = args.copy()
    key = args.pop("id", None)
    if name == "video_upload":
        try:
            chunk = base64.b64decode(args["data"], validate=True)
        except (ValueError, TypeError, binascii.Error):
            raise Problem("Base64 无效")
        if len(chunk) > 2 * 1024**2:
            raise Problem("分块请控制在 2 MiB 以内")
        key = jobs.receive(
            io.BytesIO(chunk), len(chunk), ip, key, args.get("offset", 0), args["final"]
        )
    elif name == "video_frame":
        poster = base64.b64encode(jobs.frame(key, args.get("anchor", 0))).decode()
        return {
            "content": [{"type": "image", "data": poster, "mimeType": "image/jpeg"}]
        }
    elif name == "video_stabilize":
        jobs.submit(key, args)
    if name in ("video_cancel", "video_delete"):
        result = jobs.remove(key, name == "video_cancel")
    else:
        result = jobs.snapshot(key, url)
    return {"content": [{"type": "text", "text": dumps(result)}]}


def rpc(jobs, url, ip, body):
    result = {"jsonrpc": "2.0", "id": None}

    def error(code, message):
        return {
            "jsonrpc": "2.0",
            "id": result["id"],
            "error": {"code": code, "message": message},
        }

    if (
        not isinstance(body, dict)
        or body.get("jsonrpc") != "2.0"
        or not isinstance(body.get("method"), str)
    ):
        return error(-32600, "Invalid request")
    if "id" not in body:
        return None
    if type(body["id"]) not in (str, int):
        return error(-32600, "Invalid request id")
    result["id"] = body["id"]
    method = body["method"]
    params = body.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Invalid parameters")
    if method == "initialize":
        version = params.get("protocolVersion")
        result["result"] = dict(
            protocolVersion=version if version in VERSIONS else VERSIONS[0],
            capabilities={"tools": {"listChanged": False}},
            serverInfo={"name": "ai-point-lan", "version": "0.11.2"},
            instructions="Use a video id from the web page or video_upload. Never pass server paths. Poll video_status until ready, then video_stabilize and poll until done.",
        )
    elif method == "ping":
        result["result"] = {}
    elif method == "tools/list":
        result["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        if params.get("name") not in [t["name"] for t in TOOLS]:
            return error(-32602, "Unknown tool")
        try:
            result["result"] = call(
                jobs, url, ip, params["name"], params.get("arguments", {})
            )
        except Problem as exc:
            result["result"] = {
                "isError": True,
                "content": [{"type": "text", "text": str(exc)}],
            }
    else:
        return error(-32601, "Method not found")
    return result


class Stream:
    def __init__(self, jobs, item, path, offset, length):
        self.jobs, self.item = jobs, item
        self.source = path.open("rb")
        self.source.seek(offset)
        self.remaining = length
        item.readers += 1

    def __iter__(self):
        while self.remaining:
            chunk = self.source.read(min(self.remaining, 256 * 1024))
            if not chunk:
                break
            self.remaining -= len(chunk)
            yield chunk

    def close(self):
        with self.jobs.lock:
            if not self.source.closed:
                self.source.close()
                self.item.readers -= 1


class NetworkSocket(socket.socket):
    def accept(self):
        conn, peer = super().accept()
        if ipaddress.ip_address(peer[0]) not in self.subnet:
            conn.close()
            raise BlockingIOError()
        return conn, peer


class Host:
    def __init__(self, address, port=PORT):
        ip = ipaddress.ip_interface(address)
        if ip.version != 4 or not any(
            ip.network.subnet_of(n)
            for n in (*PRIVATE, ipaddress.ip_network("127.0.0.0/8"))
        ):
            raise ValueError("请选择局域网网卡")
        self.assets = {
            k: (Path(__file__).parent / "web" / f).read_bytes()
            for k, f in ASSETS.items()
        }
        self.channels = {}
        self.stopping = threading.Event()
        self.done = threading.Event()
        s = NetworkSocket(socket.AF_INET, socket.SOCK_STREAM)
        self.subnet = s.subnet = ip.network
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((str(ip.ip), port))
            self.authority = f"{ip.ip}:{s.getsockname()[1]}"
            self.url = "http://" + self.authority
            self.server = create_server(
                self,
                sockets=[s],
                map=self.channels,
                threads=5,
                connection_limit=16,
                channel_timeout=90,
                max_request_body_size=LIMIT + 1,
                max_request_header_size=16384,
                clear_untrusted_proxy_headers=True,
            )
            self.jobs = Queue()
        except Exception:
            s.close()
            raise
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        try:
            while not self.stopping.is_set() and self.channels:
                wasyncore.loop(timeout=0.25, count=1, map=self.channels)
        finally:
            try:
                self.server.task_dispatcher.shutdown(timeout=3)
                wasyncore.close_all(self.channels)
                self.jobs.shutdown()
            finally:
                self.done.set()

    def stop(self):
        self.stopping.set()

    def __call__(self, env, start):
        def respond(value, code=200, kind=JSON, extra=(), length=None):
            headers = [
                ("Content-Type", kind),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("X-Frame-Options", "DENY"),
                (
                    "Content-Security-Policy",
                    "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
                ),
                *extra,
            ]
            if length is None:
                if not isinstance(value, bytes):
                    value = dumps(value).encode()
                length = len(value)
                value = [value]
            start(
                f"{code} {HTTPStatus(code).phrase}",
                headers + [("Content-Length", str(length))],
            )
            return value

        try:
            method = env["REQUEST_METHOD"]
            ip = env["REMOTE_ADDR"]
            if self.stopping.is_set():
                raise Problem("服务已停止", 503)
            if (
                ipaddress.ip_address(ip) not in self.subnet
                or env.get("HTTP_HOST") != self.authority
            ):
                raise Problem("仅支持本局域网地址", 403)
            if (
                env.get("HTTP_ORIGIN", self.url) != self.url
                or env.get("HTTP_SEC_FETCH_SITE") == "cross-site"
            ):
                raise Problem("来源不受支持", 403)
            path = env["PATH_INFO"]
            if path in self.assets and method == "GET":
                return respond(
                    self.assets[path], kind=MIME[ASSETS[path].split(".")[-1]]
                )
            if path == "/mcp" and method != "POST":
                return respond(
                    {"error": "POST required"}, 405, extra=[("Allow", "POST")]
                )
            size = int(env.get("CONTENT_LENGTH") or 0)
            stream = env["wsgi.input"]
            mime = env.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
            jobs = self.jobs

            def payload(maximum):
                if mime != "application/json":
                    raise Problem("需要 JSON", 415)
                if not 0 < size <= maximum:
                    raise Problem("请求长度错误", 413)
                return json.loads(stream.read(size))

            def status(key):
                return respond(jobs.snapshot(key, self.url))

            if path == "/mcp":
                if env.get("HTTP_MCP_PROTOCOL_VERSION", VERSIONS[0]) not in VERSIONS:
                    raise Problem("Unsupported MCP protocol version")
                try:
                    body = payload(3 * 1024**2)
                except (UnicodeError, ValueError):
                    return respond(
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {"code": -32700, "message": "Parse error"},
                        },
                        400,
                    )
                reply = rpc(jobs, self.url, ip, body)
                return respond(reply) if reply is not None else respond(b"", 202)
            if path == "/api/videos" and method == "POST":
                if mime not in (
                    "application/octet-stream",
                    "video/mp4",
                    "video/quicktime",
                ):
                    raise Problem("请选择 MP4 或 MOV", 415)
                return status(jobs.receive(stream, size, ip))
            match = re.fullmatch(
                r"/api/([a-zA-Z0-9_-]{24})(?:/(poster|subjects|render|download|cancel|delete))?",
                path,
            )
            if match:
                key, action = match.groups()
                if not action and method == "GET":
                    return status(key)
                if method == "POST" and action in ("render", "cancel", "delete"):
                    data = payload(8192)
                    if action == "render":
                        jobs.submit(key, data)
                        return status(key)
                    return respond(jobs.remove(key, action == "cancel"))
                if method == "GET" and action in ("poster", "subjects"):
                    query = env.get("QUERY_STRING", "")
                    if query and not re.fullmatch("anchor=[0-9]{1,5}", query):
                        raise Problem("参考帧无效")
                    jpg = jobs.frame(key, int(query[7:] or 0))
                    if action == "subjects":
                        import numpy as np
                        import cv2 as cv
                        from subjects import candidates

                        return respond(
                            {
                                "choices": candidates(
                                    cv.imdecode(
                                        np.frombuffer(jpg, np.uint8), cv.IMREAD_COLOR
                                    )
                                )
                            }
                        )
                    return respond(jpg, kind="image/jpeg")
                if method in ("GET", "HEAD") and action in ("poster", "download"):
                    with jobs.lock:
                        a = jobs.find(key)
                        if action == "poster" and a.info:
                            return respond(
                                (a.folder / "poster.jpg").read_bytes(),
                                kind="image/jpeg",
                            )
                        if action == "download" and a.state == "done":
                            file = a.folder / "result.mp4"
                            n = file.stat().st_size
                            extra = [
                                (
                                    "Content-Disposition",
                                    "attachment; filename=AI-Point-60fps.mp4",
                                ),
                                ("Accept-Ranges", "bytes"),
                            ]
                            lo, hi, code = 0, n - 1, 200
                            if env.get("HTTP_RANGE"):
                                m = re.fullmatch(
                                    r"bytes=(\d{1,12})-(\d{0,12})", env["HTTP_RANGE"]
                                )
                                if not m:
                                    raise Problem("无效范围", 416)
                                lo, hi, code = int(m[1]), min(int(m[2] or hi), hi), 206
                                if lo > hi:
                                    raise Problem("无效范围", 416)
                                extra.append(("Content-Range", f"bytes {lo}-{hi}/{n}"))
                            length = hi - lo + 1
                            body = (
                                Stream(jobs, a, file, lo, length)
                                if method == "GET"
                                else []
                            )
                            return respond(body, code, "video/mp4", extra, length)
            raise Problem("找不到请求的内容", 404)
        except Problem as ex:
            return respond({"error": str(ex)}, ex.status)
        except (ValueError, UnicodeError, RecursionError):
            return respond({"error": "无效的请求"}, 400)
        except Exception:
            return respond({"error": "主机处理出错，请检查磁盘空间或重试"}, 500)
