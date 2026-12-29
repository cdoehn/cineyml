"""FFmpeg mit typisierten Eingaben und einem intern erzeugten Filtergraphen aufrufen."""

import json
import subprocess
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path

from ..cut import Cut
from ..project.data import ProjectError
from ..runtime import inspect_environment
from .audio import audio
from .pictures import pictures


def frame_selection(indices, fps):
    """Select decoded frames by ordinal, then expose each until the next timestamp."""
    from collections import Counter

    counts = Counter(indices)
    runs = []
    holds = ["N"]
    for i, (frame, repeats) in enumerate(counts.items()):
        if not runs or runs[-1][1] + 1 != frame:
            runs.append([frame, frame])
        else:
            runs[-1][1] = frame
        if repeats > 1:
            holds.append(f"{repeats - 1}*gte(N,{i + 1})")
    select = "+".join(f"between(n,{a},{b})" for a, b in runs)
    return [
        f"trim=end_frame={indices[-1] + 1}",
        f"select='{select}'",
        f"settb=expr={1 / fps}",
        f"setpts='{'+'.join(holds)}'",
    ]


def _command(command, *, fds=(), timeout=None, cwd=None):
    try:
        result = subprocess.run(
            command,
            pass_fds=fds,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectError(f"{command[0]} is unavailable or not responding.") from exc
    if result.returncode:
        raise ProjectError(f"{command[0]} could not finish processing the media.")
    return result.stdout


def _check_features(option, required, kind):
    text = _command(["ffmpeg", "-hide_banner", option], timeout=15).decode("utf-8", "replace")
    names = {parts[1] for line in text.splitlines() if len(parts := line.split()) >= 2}
    missing = required - names
    if missing:
        raise ProjectError(f"FFmpeg – missing {kind} · {', '.join(sorted(missing))}.")


def _seconds(value):
    return f"{float(value):.9f}"


class Graph:
    def __init__(self, cut: Cut, profile: dict, window):
        self.cut = cut
        self.window = window
        self.width = profile["width"]
        self.height = profile["height"]
        self.sources = []
        self.filters = set()
        self.graph = []
        self.planes = []
        self.files = {}
        self.language = None
        self.solo = set()
        from ..encoding import resolve

        self.encoding = resolve({}, "film")
        self.mute = set()

    def resource(self, content, suffix):
        name = f"input{len(self.files)}.{suffix}"
        self.files[name] = content
        return name

    def input(self, path: Path):
        index = len(self.sources)
        self.sources.append(path)
        return index

    def chain(self, inputs, operations, label):
        self.filters.update(part.split("=", 1)[0] for part in operations)
        self.graph.append(inputs + ",".join(operations) + f"[{label}]")
        return f"[{label}]"

    def picture(self, item, index):
        source = item.clip.picture
        w, h = self.width, self.height
        fps = self.cut.fps
        frames = item.end_frame - item.first_frame
        if source.path:
            inputs = f"[{self.input(source.path)}:v:0]"
            ops = []
            indices = None if item.clip.original else item.clip.shot.source.value.get("frame_map")
            if indices:
                ops.extend(frame_selection(indices, fps))
            elif source.kind == "video":
                ops.extend(
                    [
                        "setpts=PTS-STARTPTS",
                        f"trim=start={_seconds(item.clip.source_start)}:duration={_seconds(item.clip.source_length)}",
                        "setpts=PTS-STARTPTS",
                    ]
                )
                if item.clip.tempo:
                    from ..tempo import pts

                    ops.extend(["settb=AVTB", pts(item.clip)])
            from .grading import corrections

            ops.extend(corrections(self.cut.finish.shots.get(item.clip.shot.id)))
            if not item.clip.framing:
                ops.extend(
                    [
                        f"scale={w}:{h}:force_original_aspect_ratio=increase:reset_sar=1",
                        f"crop={w}:{h}:exact=1",
                        "setsar=1",
                    ]
                )
            ops.extend(
                [
                    "format=yuva444p" if item.projection else "format=yuv444p",
                    "tpad=stop_mode=clone:stop=1",
                    f"fps=fps={fps}:eof_action=pass",
                    f"tpad=stop_mode=clone:stop={frames}",
                ]
            )
        else:
            inputs = ""
            ops = [f"color=c=black:s={w}x{h}:r={fps}", "format=yuv444p"]
        ops.extend([f"trim=end_frame={frames}", f"settb=expr={1 / fps}", "setpts=N"])
        if item.clip.framing:
            from .framing import filters

            ops.extend(filters(item.clip.framing, w, h))
        return self.chain(inputs, ops, f"v{index}")

    def compose(self):
        pictures(self)
        audio(self)

    def preflight(self):
        environment = inspect_environment()
        for name in ("ffmpeg", "ffprobe"):
            if getattr(environment, name).status != "ok":
                raise ProjectError(f"{name} is missing or unavailable.")
        _check_features("-filters", self.filters, "Filter")
        _check_features("-encoders", {"libx264", "aac"}, "Encoder")
        return environment

    def run_graph(self, folder, outputs):
        # Validate animated geometry only for a real encode, never for --dry-run.
        for plane, first, count in self.planes:
            plane.check_frames(first, count, self.cut.fps)
        with ExitStack() as stack:
            command = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-xerror",
                "-filter_complex_threads",
                "2",
            ]
            fds = []
            for path in self.sources:
                descriptor = stack.enter_context(path.open("rb", buffering=0)).fileno()
                fds.append(descriptor)
                command.extend(
                    [
                        "-protocol_whitelist",
                        "fd",
                        "-fd",
                        str(descriptor),
                        "-threads",
                        "2",
                        "-i",
                        "fd:",
                    ]
                )
            script = folder / "filters.txt"
            script.write_text(";\n".join(self.graph), encoding="utf-8")
            command.extend(["-/filter_complex", str(script), *outputs])
            for name, data in self.files.items():
                (folder / name).write_bytes(data)
            _command(command, fds=fds, cwd=folder)

    def mp4(self, target):
        from ..encoding import video_args

        pix_fmt = "yuv444p" if self.window.width % 2 or self.window.height % 2 else "yuv420p"
        return [
            "-map",
            "[video]",
            "-map",
            "[audio]",
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            *video_args(self.encoding),
            *color_flags(self.cut, getattr(self, "portable", False)),
            "-pix_fmt",
            pix_fmt,
            "-r",
            str(self.cut.fps),
            "-threads",
            "4",
            "-c:a",
            "aac",
            "-b:a",
            str(self.encoding["audio_bitrate"]),
            "-ar",
            str(self.cut.audio_fps),
            "-movflags",
            "+faststart",
            "-movie_timescale",
            str(self.cut.audio_fps),
            str(target),
        ]

    def encode(self, target: Path):
        self.run_graph(target.parent, self.mp4(target))
        if not getattr(self, "portable", False):
            self.verify(target)

    def verify(self, target: Path):
        data = _command(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-of",
                "json",
                "-show_entries",
                "stream=codec_name,width,height,avg_frame_rate,nb_frames,duration_ts,time_base,sample_rate",
                str(target),
            ],
            timeout=60,
        )
        try:
            video, audio = json.loads(data)["streams"]
            samples = Fraction(audio["time_base"]) * audio["duration_ts"] * self.cut.audio_fps
            if (
                video["codec_name"] == "h264"
                and video["width"] == self.window.width
                and video["height"] == self.window.height
                and int(video["nb_frames"]) == self.window.frames
                and Fraction(video["avg_frame_rate"]) == self.cut.fps
                and audio["codec_name"] == "aac"
                and int(audio["sample_rate"]) == self.cut.audio_fps
                and samples == self.window.samples
            ):
                return
        except ValueError, TypeError, KeyError, ZeroDivisionError:
            pass
        raise ProjectError("Video or audio track does not match the calculated edit.")


def color_flags(cut, portable=False):
    profile = cut.finish.output
    return (
        ["-colorspace", profile, "-color_primaries", profile, "-color_trc", profile]
        if cut.finish.active or portable
        else []
    )
