"""Opt-in file measurements. No generation or render is part of a check."""

import json
import math
import re
import subprocess
import time
from fractions import Fraction

from ..media import fingerprint
from ..project.data import Field, ProjectError
from ..project.paths import resolve
from . import meters

CHECKS = {
    "video.pixel_format": ("metadata", "Pixel format and bits per sample"),
    "video.histogram": ("video", "Y, Cb and Cr, 256 full-range bins on a 64 by 36 sample"),
    "video.waveform": ("video", "Luma distribution by horizontal position, 16 by 16"),
    "video.rgb_parade": ("video", "Red, green and blue distributions by position, 16 by 16 each"),
    "video.vectorscope": ("video", "Cb and Cr distribution, 16 by 16"),
    "video.shifts": ("video", "Consecutive frames with mean luma changes above 40 code values"),
    "audio.balance": ("audio", "Right minus left RMS level in dB"),
    "audio.dc_offset": ("audio", "Stereo means relative to full scale"),
    "audio.mono_compatibility": ("audio", "Mono fold-down power change in dB"),
    "audio.sample_count": ("audio", "Samples per channel"),
    "audio.pcm_match": ("audio", "Compare delivered master audio with its mix WAV"),
    "video.color_tags": ("metadata", "Declared range, primaries, transfer and matrix"),
    "video.dimensions": ("metadata", "Encoded width and height in pixels"),
    "video.frame_rate": ("metadata", "Average frames per second"),
    "video.frame_count": ("video", "Number of decoded frames"),
    "video.clipping": ("video", "Luma and chroma extrema, clipped frame count"),
    "audio.integrated_loudness": ("audio", "Integrated loudness in LUFS"),
    "audio.true_peak": ("audio", "Oversampled true peak in dBTP"),
    "audio.sample_peak": ("audio", "Sample peak in dBFS"),
    "audio.loudness_range": ("audio", "Loudness range in LU"),
    "audio.momentary": ("audio", "Maximum momentary loudness in LUFS"),
    "audio.short_term": ("audio", "Maximum short-term loudness in LUFS"),
    "audio.clipping": ("audio", "Count of samples at full scale"),
    "audio.silence": ("audio", "Intervals below -60 dBFS for at least 0.1 seconds"),
    "audio.phase": ("audio", "Lowest stereo phase correlation"),
    "av.sync": ("metadata", "Difference of stream boundaries in seconds"),
    "file.integrity": ("hash", "SHA-256 compared with the delivery manifest"),
}


def describe(name):
    if name not in CHECKS:
        raise ProjectError(f"Unknown check {name}.")
    cost, meaning = CHECKS[name]
    return dict(
        id=name,
        scope="file, media, shot source or delivery",
        partial=cost in ("audio", "video") and name != "audio.pcm_match",
        stems=cost in ("hash", "audio") and name != "audio.pcm_match",
        cost=cost,
        description=meaning,
        decode=cost in ("audio", "video"),
        example=f"cineyml check run --delivery output/delivery-id --only {name}",
        requires="ffprobe"
        if cost == "metadata"
        else "ffmpeg"
        if cost != "hash"
        else "delivery.json",
    )


def selection(cfg, operation, checks=None, only=None, all_checks=False):
    if sum(map(bool, (checks, only, all_checks))) > 1:
        raise ProjectError("Choose --only, --checks or --all.")
    name = checks or cfg.get("on_" + operation, "none")
    if not isinstance(name, str):
        raise ProjectError("Expected the name of a check set.")
    if all_checks:
        ids = list(CHECKS)
    elif only:
        ids = only
    elif name == "none":
        ids = []
    elif name in cfg.get("sets", {}):
        ids = cfg["sets"][name]
    elif name in CHECKS:
        ids = [name]
    else:
        raise ProjectError("Unknown check set.")
    if not isinstance(ids, list) or not all(isinstance(s, str) and s in CHECKS for s in ids):
        raise ProjectError("Invalid check selection.")
    return list(dict.fromkeys(ids))


def _read(path, args, metadata=False, *, bounds=None):
    if metadata:
        from ..analysis_cache import measure
        from ..media import count_frames

        if "-count_frames" in args and bounds is None:
            return dict(streams=[dict(nb_read_frames=str(count_frames(path)))])
        with path.open("rb") as stream:

            def facts():
                cmd = [
                    "ffprobe",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "fd",
                    *args,
                    "-of",
                    "json",
                    "fd:",
                ]
                result = subprocess.run(
                    cmd, stdin=stream, capture_output=True, check=False, timeout=3600
                )
                if result.returncode:
                    raise ProjectError("Measurement unavailable. Check streams.")
                data = json.loads(result.stdout)
                for row in data["streams"]:
                    tags = row.pop("tags", {})
                    if re.fullmatch(r"[0-9:.]+", tags.get("DURATION", "")):
                        row["tags"] = {"DURATION": tags["DURATION"]}
                    row.pop("side_data_list", None)
                return data

            return measure(stream, "streams", [args, bounds], facts)
    seek, args = meters.selection(bounds, args)
    with path.open("rb") as stream:
        cmd = [
            "ffmpeg",
            "-v",
            "info",
            "-nostats",
            "-hide_banner",
            "-nostdin",
            "-protocol_whitelist",
            "fd",
            *seek,
            "-i",
            "fd:",
            *args,
            "-f",
            "null",
            "-",
        ]
        p = subprocess.run(
            cmd,
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=3600,
        )
    if p.returncode:
        raise ProjectError("Measurement unavailable. Check streams and FFmpeg filters.")
    return p.stderr.decode(errors="replace")


def _number(data, pattern):
    found = re.findall(pattern, data)
    if not found:
        return None
    v = float(found[-1])
    return v if math.isfinite(v) else None


def measure(path, bounds=None):
    log = _read(
        path,
        ["-map", "0:a:0", "-vn", "-af", "ebur128=peak=true+sample:framelog=info"],
        bounds=bounds,
    )
    summary = log.rpartition("Summary:")[2]
    true = _number(summary.rpartition("True peak:")[2], r"Peak:\s+(-?[\d.]+)")
    sample = _number(summary.partition("True peak:")[0], r"Peak:\s+(-?[\d.]+)")
    lufs = _number(summary, r"\bI:\s+(-?[\d.]+) LUFS")
    if lufs is not None and lufs <= -70:
        lufs = None

    def maximum(key):
        vals = [float(v) for v in re.findall(r"\b" + key + r":\s+(-?[\d.]+)", log)]
        return max((v for v in vals if v > -70), default=None)

    return dict(
        integrated_loudness=lufs,
        true_peak=true,
        sample_peak=sample,
        loudness_range=_number(summary, r"LRA:\s+([\d.]+) LU") if lufs is not None else None,
        momentary=maximum("M"),
        short_term=maximum("S"),
    )


def run(path, ids, *, expected=None, targets=None, bounds=None):
    if not ids:
        return []
    targets = targets or {}
    expected = expected or {}
    rows = []
    values = {}
    streams = None
    stereo = scopes = None
    for name in ids:
        started = time.monotonic()
        value = None
        reason = None
        status = "passed"
        try:
            if bounds is not None and not describe(name)["partial"]:
                status = "not_applicable"
                reason = "Whole-file check. Omit the interval or scene to request it."
            elif name == "file.integrity":
                if "sha256" not in expected:
                    status = "not_applicable"
                else:
                    value = fingerprint(path)[1]
                    if value != expected["sha256"]:
                        status = "failed"
            elif name == "video.frame_count" and bounds is not None:
                log = _read(
                    path,
                    ["-map", "0:V:0", "-an", "-fps_mode", "passthrough", "-progress", "pipe:2"],
                    bounds=bounds,
                )
                value = int(re.findall(r"(?m)^frame=(\d+)", log)[-1])
                if value == 0:
                    raise ValueError
            elif name == "video.frame_count":
                data = _read(
                    path,
                    [
                        "-select_streams",
                        "V:0",
                        "-count_frames",
                        "-show_entries",
                        "stream=nb_read_frames",
                    ],
                    True,
                )
                value = int(data["streams"][0]["nb_read_frames"])
                if value != expected.get("frames", value):
                    status = "failed"
            elif name == "video.clipping":
                data = _read(
                    path,
                    [
                        "-map",
                        "0:V:0",
                        "-an",
                        "-vf",
                        "format=yuv444p,signalstats,metadata=mode=print",
                    ],
                    bounds=bounds,
                )
                value = {}
                for component in "YUV":
                    for fn in ("MIN", "MAX"):
                        key = component + fn
                        nums = [int(n) for n in re.findall("signalstats." + key + r"=(\d+)", data)]
                        value[key] = (min if fn == "MIN" else max)(nums)
                        if key == "YMAX":
                            value["highlight_frames"] = sum(n >= 235 for n in nums)
                        if key == "YMIN":
                            value["black_frames"] = sum(n <= 16 for n in nums)
                if value["YMIN"] < 16 or value["YMAX"] > 235:
                    status = "failed"
            elif name == "audio.silence":
                data = _read(
                    path,
                    ["-map", "0:a:0", "-vn", "-af", "silencedetect=n=-60dB:d=0.1"],
                    bounds=bounds,
                )
                value = [
                    (key, float(t)) for key, t in re.findall(r"silence_(start|end): ([\d.]+)", data)
                ]
            elif name == "audio.phase":
                data = _read(
                    path,
                    ["-map", "0:a:0", "-vn", "-af", "aphasemeter=video=0,ametadata=mode=print"],
                    bounds=bounds,
                )
                value = min(
                    float(t) for t in re.findall(r"lavfi.aphasemeter.phase=(-?[\d.]+)", data)
                )
                if value < -0.5:
                    status = "failed"
            elif name == "audio.pcm_match":
                if "mix" not in expected:
                    status = "not_applicable"
                else:
                    from .master import pcm_digest

                    mix = expected["mix"]
                    if not mix.is_file() or mix.resolve() != mix:
                        raise ValueError
                    value = pcm_digest(path) == pcm_digest(mix)
                    if not value:
                        status = "failed"
            elif name in (
                "audio.clipping",
                "audio.balance",
                "audio.dc_offset",
                "audio.mono_compatibility",
                "audio.sample_count",
            ):
                if stereo is None:
                    stereo = meters.audio(path, bounds)
                value = stereo[name.split(".")[1]]
                if value is None:
                    status = "unavailable"
                elif (
                    (name == "audio.clipping" and value)
                    or (name == "audio.mono_compatibility" and value < -6)
                    or (name == "audio.dc_offset" and max(map(abs, value)) > 0.01)
                    or (
                        name == "audio.sample_count"
                        and bounds is None
                        and "samples" in expected
                        and value != expected["samples"]
                    )
                ):
                    status = "failed"
            elif name in (
                "video.histogram",
                "video.waveform",
                "video.rgb_parade",
                "video.vectorscope",
                "video.shifts",
            ):
                if scopes is None:
                    scopes = meters.picture(path, bounds)
                value = scopes[name.split(".")[1]]
            elif name.startswith("audio."):
                if not values:
                    values = measure(path, bounds)
                value = values[name.split(".")[-1]]
                if value is None:
                    status = "unavailable"
                    reason = "Silence or insufficient duration."
                elif name == "audio.true_peak" and value > targets.get("max_true_peak_dbtp", 0):
                    status = "failed"
                elif (
                    name == "audio.integrated_loudness"
                    and "target_lufs" in targets
                    and abs(value - targets["target_lufs"]) > targets.get("tolerance_lu", 0.5)
                ):
                    status = "failed"
            else:
                if streams is None:
                    streams = _read(path, ["-show_streams"], True)["streams"]
                v = next(s for s in streams if s["codec_type"] == "video")
                if name == "video.pixel_format":
                    fmt = v["pix_fmt"]
                    depth = re.search(r"(?:p|rgb|gray)(9|10|12|14|16)(?:le|be)$", fmt)
                    value = dict(
                        format=fmt,
                        bit_depth=int(v.get("bits_per_raw_sample") or (depth[1] if depth else 8)),
                    )
                    if expected.get("bit_depth", value["bit_depth"]) != value["bit_depth"]:
                        status = "failed"
                if name == "video.color_tags":
                    value = {
                        k: v.get(k)
                        for k in ("color_range", "color_space", "color_transfer", "color_primaries")
                    }
                    if (
                        not all(value.values())
                        or "color_space" in expected
                        and any(
                            value[k] != expected["color_space"] for k in value if k != "color_range"
                        )
                    ):
                        status = "failed"
                if name == "video.dimensions":
                    value = [v["width"], v["height"]]
                    if "width" in expected and value != [expected["width"], expected["height"]]:
                        status = "failed"
                if name == "video.frame_rate":
                    value = v["avg_frame_rate"]
                    if "fps" in expected and Fraction(value) != Fraction(str(expected["fps"])):
                        status = "failed"
                if name == "av.sync":
                    a = next(s for s in streams if s["codec_type"] == "audio")

                    def duration(stream):
                        if "duration" in stream:
                            return float(stream["duration"])
                        hours, minutes, seconds = stream["tags"]["DURATION"].split(":")
                        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

                    start = float(a.get("start_time", 0)) - float(v.get("start_time", 0))
                    value = dict(start=start, end=start + duration(a) - duration(v))
                    if max(abs(x) for x in value.values()) > 1 / float(
                        Fraction(v["avg_frame_rate"])
                    ):
                        status = "failed"
        except (
            ProjectError,
            ValueError,
            TypeError,
            OSError,
            KeyError,
            StopIteration,
            IndexError,
            ZeroDivisionError,
            subprocess.SubprocessError,
        ):
            status = "unavailable"
            reason = "Missing stream or measurement."
        rows.append(
            dict(
                id=name,
                file=path.name,
                status=status,
                value=value,
                scope="interval" if bounds is not None else "file",
                **({"partial": True, "range_seconds": bounds} if bounds is not None else {}),
                cached=False,
                reason=reason
                or (
                    "Outside expected limits."
                    if status == "failed"
                    else "Requires a delivery."
                    if status == "not_applicable"
                    else None
                ),
                elapsed_ms=round((time.monotonic() - started) * 1000, 3),
            )
        )
    return rows


def passage(folder, scene, number):
    marker = folder / "mixes" / "mix.json"
    if marker.resolve() != marker or not marker.is_file():
        raise ProjectError("Missing or linked timing report.")
    try:
        report = json.loads(marker.read_bytes())
        fps = Fraction(str(report["settings"]["fps"]))
        groups = []
        active = False
        for shot in report["shots"]:
            if shot["scene"] == scene:
                if active:
                    groups[-1][1] = shot["end_frame"]
                else:
                    groups.append([shot["first_frame"], shot["end_frame"]])
            active = shot["scene"] == scene
        if not groups:
            raise ProjectError("Scene is absent from the delivery.")
        if number is None and len(groups) > 1:
            raise ProjectError("Repeated scene. Select --passage starting at 1.")
        n = 1 if number is None else int(number)
        if not 1 <= n <= len(groups):
            raise ProjectError("No matching passage.")
        start, end = groups[n - 1]
        if fps <= 0 or not 0 <= start < end <= report["frames"]:
            raise ValueError
        return float(start / fps), float(end / fps)
    except ProjectError:
        raise
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError) as exc:
        raise ProjectError("Invalid delivery timing or passage.") from exc


def delivery(root, path, *, track=None, group=None):
    folder = resolve(root, Field(str(path), "Delivery"))
    marker = folder / "delivery.json"
    if marker.is_symlink() or not marker.is_file():
        raise ProjectError("Missing or linked delivery inventory.")
    try:
        report = json.loads(marker.read_bytes())
        name = "master.mkv" if report["profile"]["codec"] == "ffv1" else "master.mov"
        if track or group:
            key = track or group
            if re.fullmatch(r"[\w.-]+", key) is None:
                raise ProjectError("Invalid stem ID.")
            name = "mixes/" + ("track-" if track else "group-") + key + ".wav"
            stem = folder / name
            if name not in report["files"] or stem.resolve() != stem or not stem.is_file():
                raise ProjectError("Missing or linked delivery stem.")
            return stem, dict(samples=report["profile"]["samples"], sha256=report["files"][name])
        source = folder / name
        if source.is_symlink() or not source.is_file():
            raise ValueError
        return source, dict(
            report["profile"], sha256=report["files"][name], mix=folder / "mixes" / "mix.wav"
        )
    except ProjectError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise ProjectError("Invalid delivery.") from exc


def failed(rows):
    return any(r["status"] in ("failed", "unavailable") for r in rows)


def gate(path, plan, expected=None):
    ids, strict, targets = plan
    rows = run(path, ids, expected=expected, targets=targets)
    return rows


def enforce(rows, plan, path):
    if plan[1] and failed(rows):
        raise ProjectError(f"Strict checks failed. Output preserved at {path}. " + json.dumps(rows))


def recheck(project, path, ids, expected, targets, refresh=False):
    """Reuse only content-bound diagnostic results. Metadata queries avoid a full file hash."""
    import os
    import shutil
    from tempfile import NamedTemporaryFile

    from .dependencies import digest

    costly = [k for k in ids if CHECKS[k][0] in ("video", "audio") and k != "audio.pcm_match"]
    if not costly:
        return run(path, ids, expected=expected, targets=targets)
    tool = shutil.which("ffmpeg")
    folder = resolve(project.root, Field(".cineyml/checks", "Check cache"))
    if folder != project.root / ".cineyml/checks" or not tool:
        raise ProjectError("Invalid cache or missing FFmpeg.")
    key = digest(
        ["meters-1", tool, os.stat(tool).st_mtime_ns, fingerprint(path), expected, targets]
    )
    target = folder / (key + ".json")
    if target.is_symlink():
        raise ProjectError("Unexpected check cache link.")
    cached = {}
    if not refresh and target.is_file():
        try:
            rows = json.loads(target.read_bytes())
            if isinstance(rows, dict):
                cached = {
                    k: dict(r, cached=True, elapsed_ms=0, file=path.name)
                    for k, r in rows.items()
                    if isinstance(r, dict)
                    and r.get("id") == k
                    and r.get("status") in ("failed", "passed")
                    and "value" in r
                }
        except OSError, ValueError:
            pass
    missing = [k for k in ids if k not in cached]
    new = run(path, missing, expected=expected, targets=targets)
    cached.update({r["id"]: r for r in new})
    if any(k in missing for k in costly):
        try:
            folder.mkdir(parents=True, mode=0o700, exist_ok=True)
            with NamedTemporaryFile(dir=folder, delete_on_close=False) as tmp:
                tmp.write(
                    json.dumps(
                        {k: v for k, v in cached.items() if k in costly}, allow_nan=False
                    ).encode()
                )
                tmp.close()
                os.replace(tmp.name, target)
        except OSError:
            pass
    return [cached[k] for k in ids]
