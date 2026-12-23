"""Create editor interchange timelines without opening or mutating any user's drafts."""

import json
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

TYPES = (
    "Premiere Pro · XML",
    "After Effects · JSX",
    "剪映专业版 · 5.9 草稿（实验性）",
    "以上三种工程",
)
DATA = Path(__file__).parent / "exchange_data"


def element(parent, tag, value=None, **attrs):
    x = ET.SubElement(parent, tag, attrs)
    if value is not None:
        x.text = str(value)
    return x


def rate(node):
    e = element(node, "rate")
    element(e, "timebase", 60)
    element(e, "ntsc", "FALSE")


def samples(node, width, height):
    e = element(node, "samplecharacteristics")
    rate(e)
    for name, v in [
        ("width", width),
        ("height", height),
        ("anamorphic", "FALSE"),
        ("pixelaspectratio", "square"),
        ("fielddominance", "none"),
    ]:
        element(e, name, v)


def premiere(folder, clips):
    root = ET.Element("xmeml", version="5")
    seq = element(root, "sequence", id="sequence-1")
    element(seq, "name", "AI Point")
    element(seq, "duration", sum(d["frames"] for d in clips))
    rate(seq)
    media = element(seq, "media")
    video = element(media, "video")
    samples(element(video, "format"), clips[0]["width"], clips[0]["height"])
    vt = element(video, "track")
    audio = element(media, "audio")
    element(audio, "numOutputChannels", 2)

    def pcm(node):
        fmt = element(node, "samplecharacteristics")
        element(fmt, "depth", 16)
        element(fmt, "samplerate", 48000)

    pcm(element(audio, "format"))
    ats = [element(audio, "track") for _ in range(2)]
    start = 0
    for index, d in enumerate(clips, 1):
        frames = d["frames"]
        tracks = [vt] + (ats if d["has_audio"] else [])
        for ch, track in enumerate(tracks):
            item = element(track, "clipitem", id=f"clip-{index}-{ch}")
            element(item, "name", d["file"].name)
            element(item, "duration", frames)
            rate(item)
            for key, v in [
                ("start", start),
                ("end", start + frames),
                ("in", 0),
                ("out", frames),
            ]:
                element(item, key, v)
            file = element(item, "file", id=f"file-{index}")
            if not ch:
                element(file, "name", d["file"].name)
                element(
                    file,
                    "pathurl",
                    d["file"]
                    .resolve()
                    .as_uri()
                    .replace("file:///", "file://localhost/"),
                )
                rate(file)
                element(file, "duration", frames)
                m = element(file, "media")
                samples(element(m, "video"), d["width"], d["height"])
                if d["has_audio"]:
                    aud = element(m, "audio")
                    pcm(aud)
                    element(aud, "channelcount", 2)
            else:
                source = element(item, "sourcetrack")
                element(source, "mediatype", "audio")
                element(source, "trackindex", ch)
            for k in range(len(tracks)):
                link = element(item, "link")
                for key, v in [
                    ("linkclipref", f"clip-{index}-{k}"),
                    ("mediatype", "audio" if k else "video"),
                    ("trackindex", k or 1),
                    ("clipindex", len(tracks[k]) if k <= ch else len(tracks[k]) + 1),
                ]:
                    element(link, key, v)
        if d.get("marker") is not None:
            marker = element(seq, "marker")
            element(marker, "name", f"Highlight {index}")
            element(marker, "in", start + d["marker"])
            element(marker, "out", -1)
        start += frames
    ET.indent(root)
    (folder / "Premiere.xml").write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'
        + ET.tostring(root, encoding="utf-8")
    )


def after_effects(folder, clips):
    # Only generated ASCII media names and numbers enter executable script text.
    info = [[d["file"].name, d["frames"], d.get("marker")] for d in clips]
    js = """(function () {
    var media = new Folder(new File($.fileName).parent.fsName + "/Media");
    var items = __ITEMS__, files = [], frames = 0, i;
    for (i=0; i<items.length; i++) {
        files[i]=new File(media.fsName + "/" + items[i][0]);
        if (!files[i].exists) { alert("Missing media " + items[i][0]); return; }
        frames+=items[i][1];
    }
    if (!app.project) app.newProject();
    app.beginUndoGroup("AI Point");
    try {
        var comp=app.project.items.addComp("AI Point", __W__, __H__, 1, frames/60, 60);
        var offset=0;
        for (i=0; i<items.length; i++) {
            var src=app.project.importFile(new ImportOptions(files[i]));
            var layer=comp.layers.add(src);
            layer.startTime=offset/60;
            layer.inPoint=offset/60;
            var fit=100*Math.min(comp.width/src.width,comp.height/src.height);
            layer.property("ADBE Transform Group").property("ADBE Scale").setValue([fit,fit]);
            if (items[i][2]!==null) layer.property("ADBE Marker").setValueAtTime((offset+items[i][2])/60,new MarkerValue("Highlight"));
            offset+=items[i][1];
            layer.outPoint=offset/60;
        }
        comp.openInViewer();
    } finally { app.endUndoGroup(); }
})();"""
    (folder / "AfterEffects.jsx").write_text(
        js.replace("__ITEMS__", json.dumps(info))
        .replace("__W__", str(clips[0]["width"]))
        .replace("__H__", str(clips[0]["height"])),
        encoding="ascii",
    )


def uid():
    return str(uuid.uuid4()).upper()


def jianying(folder, clips):
    def load(name):
        return json.loads((DATA / name).read_text(encoding="utf8"))

    project = load("draft_content_template.json")
    meta = load("draft_meta_info.json")
    track = dict(
        id=uid(),
        type="video",
        attribute=0,
        flag=0,
        name="AI Point",
        is_default_name=False,
        segments=[],
    )
    project.update(id=uid(), name=folder.name, fps=60.0, tracks=[track])
    w, h = clips[0]["width"], clips[0]["height"]
    project["canvas_config"].update(width=w, height=h)
    total = 0
    for d in clips:
        start = round(total * 1e6 / 60)
        total += d["frames"]
        end = round(total * 1e6 / 60)
        duration = end - start
        mid, sid = uid(), uid()
        crop = dict(
            upper_left_x=0.0,
            upper_left_y=0.0,
            lower_left_x=0.0,
            lower_left_y=1.0,
            upper_right_x=1.0,
            upper_right_y=0.0,
            lower_right_x=1.0,
            lower_right_y=1.0,
        )
        project["materials"]["videos"].append(
            dict(
                id=mid,
                material_id=mid,
                local_material_id=uid(),
                duration=round(d["frames"] * 1e6 / 60),
                type="video",
                material_name=d["file"].name,
                path=d["file"].resolve().as_posix(),
                width=d["width"],
                height=d["height"],
                crop=crop,
                crop_ratio="free",
                crop_scale=1.0,
                category_name="local",
                check_flag=63487,
                has_audio=d["has_audio"],
            )
        )
        project["materials"]["speeds"].append(
            dict(id=sid, type="speed", mode=0, speed=1.0, curve_speed=None)
        )
        clip = dict(
            alpha=1.0,
            flip=dict(horizontal=False, vertical=False),
            rotation=0.0,
            scale=dict(x=1.0, y=1.0),
            transform=dict(x=0.0, y=0.0),
        )
        track["segments"].append(
            dict(
                id=uid(),
                material_id=mid,
                extra_material_refs=[sid],
                source_timerange=dict(start=0, duration=round(d["frames"] * 1e6 / 60)),
                target_timerange=dict(start=start, duration=duration),
                speed=1.0,
                volume=1.0,
                visible=True,
                clip=clip,
                common_keyframes=[],
                keyframe_refs=[],
                render_index=0,
                uniform_scale=dict(on=True, value=1.0),
            )
        )
    project["duration"] = end
    meta.update(
        draft_id=project["id"],
        draft_name=folder.name,
        draft_fold_path=folder.resolve().as_posix(),
        draft_root_path=folder.parent.resolve().as_posix(),
        tm_duration=end,
        tm_draft_create=int(time.time() * 1e6),
        tm_draft_modified=int(time.time() * 1e6),
    )
    for name, data in [("draft_content", project), ("draft_meta_info", meta)]:
        (folder / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf8"
        )


def write(folder, clips, kind):
    for key, fn in zip(TYPES, (premiere, after_effects, jianying)):
        if kind in (key, TYPES[-1]):
            fn(folder, clips)
    (folder / "使用说明.txt").write_text(
        "请保留整个目录。每条素材可独立剪切和重排，防抖、变速和声音已合成到 Media 成片。需要改原参数请另存 AI Point 工程。\n"
        "Premiere Pro 可导入 Premiere.xml。After Effects 从文件菜单运行 AfterEffects.jsx。按首条素材的画幅创建时间线，混合画幅请复核缩放。\n"
        "剪映 Windows 5.9 实验草稿请将整个文件夹复制到草稿目录，保留原路径的 Media。其他版本若无法识别，可直接按文件名顺序导入 Media。\n"
        "XML 和剪映草稿包含本机媒体绝对路径，分享前请检查。",
        encoding="utf8",
    )
