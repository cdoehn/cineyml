"""Mediendaten aus einer bereits geöffneten Datei lesen, ohne weitere Quellen zu laden."""

import hashlib
import json
import math
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .analysis_cache import measure
from .project.data import ProjectError

PICTURES = {
    "png_pipe": ("image/png", "png"),
    "jpeg_pipe": ("image/jpeg", "jpg"),
    "webp_pipe": ("image/webp", "webp"),
}
AUDIO = {
    "wav": ("audio/wav", "wav"),
    "mp3": ("audio/mpeg", "mp3"),
    "flac": ("audio/flac", "flac"),
    "ogg": ("audio/ogg", "ogg"),
    "aac": ("audio/aac", "aac"),
    "aiff": ("audio/aiff", "aiff"),
    "mov": ("audio/mp4", "m4a"),
    "matroska": ("audio/webm", "webm"),
}


@dataclass(frozen=True)
class Media:
    kind: str
    mime: str
    extension: str
    properties: dict
    exact_duration: Fraction | None = None
    frame_count: int | None = None
    frame_rate: Fraction | None = None

    @property
    def duration(self):
        return self.properties.get("duration")

    def fits(self, kind: str) -> bool:
        return self.kind == ("audio" if kind in {"sound", "music", "speech"} else kind)


def fingerprint(path: Path) -> tuple[int, str]:
    with path.open("rb") as stream:
        return path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest()


def _inspect(data: dict, header: bytes) -> Media:
    container = data["format"]
    fmt = container["format_name"].split(",")[0]
    video = next(
        (
            s
            for s in data["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    primary = video or audio
    if not primary or not any(
        f.get("media_type") == primary["codec_type"] for f in data.get("frames", [])
    ):
        raise ValueError
    props = {"codec": primary["codec_name"]}
    if video:
        props.update(width=video["width"], height=video["height"])
        sar = video.get("sample_aspect_ratio", "1:1")
        rotation = next(
            (x["rotation"] for x in video.get("side_data_list", []) if "rotation" in x), 0
        )
        if rotation:
            props["rotation"] = rotation
        if sar not in ("1:1", "N/A", "0:1"):
            props["sar"] = sar
        if not (video["width"] > 0 and video["height"] > 0):
            raise ValueError
        if fmt in PICTURES:
            return Media("image", *PICTURES[fmt], props)
        if fmt == "mov":
            quicktime = container.get("tags", {}).get("major_brand", "").strip() == "qt"
            filetype = ("video/quicktime", "mov") if quicktime else ("video/mp4", "mp4")
        elif fmt == "matroska":
            filetype = (
                ("video/webm", "webm")
                if b"\x42\x82\x84webm" in header
                else ("video/x-matroska", "mkv")
            )
        elif fmt == "avi":
            filetype = ("video/x-msvideo", "avi")
        else:
            raise ValueError
        if video.get("avg_frame_rate") not in (None, "0/0", "0/1"):
            props["fps"] = float(Fraction(video["avg_frame_rate"]))
    else:
        filetype = AUDIO[fmt]
    if audio:
        props.update(audio_fps=int(audio["sample_rate"]), channels=audio["channels"])
        if video:
            props["audio_codec"] = audio["codec_name"]
    length = primary.get("duration") or container.get("duration")
    if length is not None:
        duration = float(length)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError
        props["duration"] = duration
    ticks = primary.get("duration_ts")
    exact = Fraction(primary["time_base"]) * ticks if type(ticks) is int and ticks > 0 else None
    rate = Fraction(video["avg_frame_rate"]) if "fps" in props else None
    count = primary.get("nb_frames")
    return Media(
        "video" if video else "audio",
        *filetype,
        props,
        exact,
        int(count) if str(count).isdigit() else None,
        rate,
    )


def probe(path: Path) -> Media:
    """fd: lässt ffprobe im Original springen und sperrt Datei- und Netzwerkprotokolle."""
    if not path.is_file():
        raise ProjectError("Media file missing or unreadable.")
    try:
        with path.open("rb", buffering=0) as stream:
            header = stream.read(256)
            stream.seek(0)
            data = measure(
                stream, "metadata", ["all", "%+#64", "fd"], lambda: _metadata(stream, header)
            )
            return _inspect(data, header)
    except FileNotFoundError as exc:
        raise ProjectError("Missing file or ffprobe.") from exc
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        ZeroDivisionError,
        subprocess.TimeoutExpired,
    ) as exc:
        raise ProjectError("Unreadable or unsupported image, video or audio.") from exc


def _metadata(stream, header):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "fd",
            "-read_intervals",
            "%+#64",
            "-show_entries",
            "stream=codec_type,codec_name,duration,duration_ts,time_base,nb_frames,width,height,sample_rate,channels,avg_frame_rate,sample_aspect_ratio:stream_side_data=rotation:"
            "stream_disposition=attached_pic:format=format_name,duration:format_tags=major_brand:frame=media_type",
            "-of",
            "json",
            "-i",
            "fd:",
        ],
        stdin=stream,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    if result.returncode:
        raise ValueError
    data = json.loads(result.stdout)
    _inspect(data, header)
    # Discard all arbitrary metadata before persisting.
    tags = data["format"].get("tags", {})
    if tags:
        data["format"]["tags"] = {
            "major_brand": "qt" if tags.get("major_brand", "").strip() == "qt" else ""
        }
    return data


def count_frames(path):
    with path.open("rb") as stream:
        return measure(stream, "count", ["V:0", "all"], lambda: _count(stream))


def _count(stream):
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "fd",
                "-select_streams",
                "V:0",
                "-count_frames",
                "-show_entries",
                "stream=nb_read_frames",
                "-of",
                "json",
                "-i",
                "fd:",
            ],
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=True,
        )
        return int(json.loads(result.stdout)["streams"][0]["nb_read_frames"])
    except (ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as exc:
        raise ProjectError("Cannot count video frames.") from exc
