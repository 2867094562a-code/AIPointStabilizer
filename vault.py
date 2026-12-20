"""Per-Windows-user model settings. Only encrypted bytes reach disk."""

import ctypes as c
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import tempfile

FILE = (
    Path(os.getenv("LOCALAPPDATA", Path.home()))
    / "AIPointStabilizer"
    / "providers.dpapi"
)


class Blob(c.Structure):
    _fields_ = [("length", wt.DWORD), ("data", c.c_void_p)]


def protect(raw, decrypt=False):
    buf = c.create_string_buffer(raw)
    src = Blob(len(raw), c.addressof(buf))
    dest = Blob()
    fn = (
        c.windll.crypt32.CryptUnprotectData
        if decrypt
        else c.windll.crypt32.CryptProtectData
    )
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(dest)):
        raise OSError("无法访问 Windows 凭据，请检查当前用户")
    try:
        return c.string_at(dest.data, dest.length)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dest.data))


def read():
    if not FILE.exists():
        return {"items": {}}
    return json.loads(protect(FILE.read_bytes(), True))


def save(name, config):
    data = read()
    if config is None:
        data["items"].pop(name, None)
        if data.get("active") == name:
            data.pop("active", None)
    else:
        data["items"][name] = config
        data["active"] = name
    payload = protect(json.dumps(data).encode())
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=FILE.parent, delete=False) as f:
        f.write(payload)
    os.replace(f.name, FILE)
