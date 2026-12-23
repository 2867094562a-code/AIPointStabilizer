"""Native Windows project container. No executable serialization or credentials."""

import json
import os
import tempfile
import zlib
from pathlib import Path

import vault

MAGIC = b"AIPOINT\x1a\x01"
EXT = ".aipoint"
LIMIT = 256 * 1024 * 1024


def write(path, data):
    path = Path(path)
    if path.suffix.lower() not in (EXT, ".aps", ".apsbatch"):
        raise ValueError("工程扩展名无效")
    src = [d for d in data.get("clips", [data])]
    for d in src:
        if any(
            p and path.resolve() == Path(p).resolve()
            for p in (d["path"], d.get("cut", {}).get("music"))
        ):
            raise ValueError("不能覆盖视频或配乐")
    raw = json.dumps(
        data, ensure_ascii=False, allow_nan=False, default=lambda x: x.tolist()
    ).encode()
    if path.suffix.lower() == EXT:
        if len(raw) > LIMIT:
            raise ValueError("工程过大，请分批保存")
        raw = MAGIC + vault.protect(zlib.compress(raw, 3))
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def read(path):
    path = Path(path)
    if path.stat().st_size > LIMIT + 1024 * 1024:
        raise ValueError("工程文件过大")
    raw = path.read_bytes()
    if path.suffix.lower() == EXT or raw.startswith(MAGIC):
        if not raw.startswith(MAGIC):
            raise ValueError("无效的 AI Point 工程或版本不兼容")
        try:
            dec = zlib.decompressobj()
            raw = dec.decompress(
                vault.protect(raw[len(MAGIC) :], decrypt=True), LIMIT + 1
            )
            if len(raw) > LIMIT or not dec.eof or dec.unused_data:
                raise ValueError
        except (OSError, zlib.error, ValueError) as ex:
            raise ValueError("工程已损坏，或未使用保存它的 Windows 账户") from ex
    return json.loads(raw)
