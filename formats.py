"""FFmpeg presets shared by the single-clip and batch exporters."""

import subprocess
from functools import lru_cache

# name -> extension, video encoder options, audio encoder options
AAC = "aac -b:a 192k"
FORMATS = {
    "MP4 · H.264": (".mp4", "libx264 -crf 17 -preset veryfast -pix_fmt yuv420p", AAC),
    "MP4 · HEVC / H.265": (
        ".mp4",
        "libx265 -preset fast -crf 21 -tag:v hvc1 -pix_fmt yuv420p",
        AAC,
    ),
    "MOV · ProRes 422": (
        ".mov",
        "prores_ks -profile:v 2 -pix_fmt yuv422p10le",
        "pcm_s16le",
    ),
    "MKV · FFV1 无损": (".mkv", "ffv1 -level 3 -pix_fmt bgr0", "flac"),
    "WebM · VP9": (
        ".webm",
        "libvpx-vp9 -crf 24 -b:v 0 -cpu-used 4 -row-mt 1 -pix_fmt yuv420p",
        "libopus -b:a 192k",
    ),
    "WAV · PCM": (".wav", "", "pcm_s16le"),
    "FLAC · 无损": (".flac", "", "flac"),
    "MP3 · 320 kbps": (".mp3", "", "libmp3lame -b:a 320k"),
    "M4A · AAC": (".m4a", "", AAC),
}
DEFAULT = next(iter(FORMATS))


@lru_cache(maxsize=1)
def available():
    info = subprocess.check_output(
        ["ffmpeg", "-hide_banner", "-encoders"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).decode(errors="replace")
    supported = {
        line.split()[1] for line in info.splitlines() if len(line.split()) >= 2
    }
    return [
        key
        for key, (_, v, a) in FORMATS.items()
        if all(opt.split()[0] in supported for opt in (v, a) if opt)
    ]
