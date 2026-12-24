"""Optional, read-only diagnostics in source frame coordinates."""

import json
import subprocess
import sys
from bisect import bisect_left
from contextlib import ExitStack
from pathlib import Path

from .media import probe
from .project.data import Field, ProjectError
from .project.loader import open_project
from .project.paths import resolve

DIRECTIONS = ("left", "right", "up", "down", "diagonal", "stationary")


def settings(ref, width=None, height=None):
    data = ref.fields(optional=("first", "end", "region", "expect", "freeze"))
    first = data.get("first", 0)
    end = data.get("end")
    if (
        type(first) is not int
        or first < 0
        or ("end" in data and (type(end) is not int or end < first + 2))
    ):
        ref.fail(
            "Expected a nonnegative first frame and at least two frames before the exclusive end."
        )
    if "expect" in data and data["expect"] not in DIRECTIONS:
        ref.fail("Invalid expected motion direction.")
    if "freeze" in data and ref["freeze"].positive(integer=True) < 2:
        ref.fail("Use at least two freeze frames.")
    if "region" in data:
        region = data["region"]
        if (
            not isinstance(region, list)
            or len(region) != 4
            or not all(type(v) is int and v >= 0 for v in region)
        ):
            ref.fail("Expected a pixel region [x, y, width, height].")
        x, y, w, h = region
        if w < 8 or h < 8 or (width is not None and (x + w > width or y + h > height)):
            ref.fail("Region must be at least 8 by 8 and fit inside the video.")
    return dict(
        first=first,
        end=end,
        region=data.get("region"),
        expect=data.get("expect"),
        freeze=data.get("freeze", 6),
    )


def _worker(files, options, module_name="vision"):
    module = Path(__file__).parent / "output" / (module_name + ".py")
    for interpreter in dict.fromkeys((sys.executable, "/usr/bin/python3")):
        try:
            proc = subprocess.run(
                [interpreter, "-I", str(module)],
                pass_fds=tuple(f["fd"] for f in files),
                input=json.dumps(dict(files=files, options=options)).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=600,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProjectError("Analysis timed out. Use a shorter source range.") from exc
        except FileNotFoundError:
            continue
        if proc.returncode == 78:
            continue
        if proc.returncode:
            raise ProjectError("Analysis failed. Check the source streams and requested range.")
        return json.loads(proc.stdout)
    raise ProjectError(
        "Optional analysis libraries are unavailable. Install python3-opencv and python3-numpy for Ubuntu's Python."
    )


def _paths(project, args):
    if args.action == "join":
        return [resolve(project.root, Field(s, "inspect")) for s in (args.left, args.right)], {}
    config = {}
    if args.shot:
        from .sources import resolve_clips

        clips, _, _ = resolve_clips(project, "storyboard")
        clip = next((c for c in clips if c.shot.id == args.shot), None)
        if clip is None:
            raise ProjectError("Unknown shot occurrence.")
        path = clip.picture.path
        config = clip.shot.source.value.get("inspection", {})
    elif args.cut:
        raise ProjectError("--cut requires --shot.")
    else:
        path = None
    if args.video:
        path = resolve(project.root, Field(args.video, "inspect"))
    if not path:
        raise ProjectError("Provide a video path or a shot with available media.")
    return [path], dict(
        config,
        **{
            k: getattr(args, k)
            for k in ("first", "end", "region", "expect", "freeze")
            if getattr(args, k) is not None
        },
    )


def _audio(project, args):
    if not 10 <= args.window_ms <= 1000 or not -119 <= args.silence_db <= 0:
        raise ProjectError(
            "Use 10 to 1000 ms per window and a silence threshold between -119 and 0 dBFS."
        )
    audio = resolve(project.root, Field(args.audio, "inspect", "audio"))
    if not probe(audio).properties.get("channels"):
        raise ProjectError("An audio stream is required.")
    with audio.open("rb") as stream:
        report = _worker(
            [dict(fd=stream.fileno())],
            dict(ms=args.window_ms, threshold=args.silence_db, attacks_only=args.action == "sync"),
            "acoustics",
        )
    if args.action == "sync":
        video = resolve(project.root, Field(args.video, "inspect", "video"))
        media = probe(video)
        if media.kind != "video" or not media.frame_rate:
            raise ProjectError("Need a video with a known frame rate.")
        props = media.properties
        with video.open("rb") as stream:
            info = dict(
                fd=stream.fileno(),
                width=props["width"],
                height=props["height"],
                rate=str(media.frame_rate),
            )
            events = _worker([info], {"flashes_only": True})["luma_changes"]
        peaks = report["attacks_ms"]
        cues = []
        for event in events:
            at = round(float(1000 * event["frame"] / media.frame_rate), 3)
            i = bisect_left(peaks, at)
            hit = min(peaks[max(0, i - 1) : i + 1], key=lambda t: abs(t - at), default=None)
            cues.append(
                dict(
                    **event,
                    video_ms=at,
                    nearest_attack_ms=hit,
                    offset_ms=round(hit - at, 3) if hit is not None else None,
                )
            )
        report = dict(
            source_fps=info["rate"], window_ms=args.window_ms, cues=cues, attacks_ms=peaks
        )
    if args.json:
        print(json.dumps(report))
    else:
        for key, value in report.items():
            if key in ("windows", "cues"):
                for entry in value:
                    print(" · ".join(f"{k} = {v}" for k, v in entry.items()))
            else:
                print(f"{key} = {value}")
    return 0


def execute(args):
    if args.action == "output":
        from .editions import approved
        from .output.destination import inspect_output

        project = (
            approved(args.project, args.approved)
            if args.approved is not None
            else open_project(args.project, args.cut)
        )
        report = inspect_output(project, "animatic" if args.animatic else "film")
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print(
                f"Verified {report['kind']} · project {report['project_id']} · cut {report['cut']}"
            )
            for entry in report["files"]:
                print(f"{entry['path']} · {entry['size_bytes']} bytes · SHA-256 {entry['sha256']}")
        return 0
    project = open_project(args.project, getattr(args, "cut", None))
    if args.action in ("sound", "sync"):
        return _audio(project, args)
    paths, config = _paths(project, args)
    files = []
    with ExitStack() as stack:
        for path in paths:
            media = probe(path)
            if media.kind != "video" and not (media.kind == "image" and args.action == "join"):
                raise ProjectError("Motion needs a video. A join accepts pictures or videos.")
            fp = stack.enter_context(path.open("rb"))
            props = media.properties
            files.append(
                dict(
                    fd=fp.fileno(),
                    width=props["width"],
                    height=props["height"],
                    rate=str(media.frame_rate) if media.frame_rate else None,
                )
            )
        options = settings(
            Field(config, "inspect", "motion"), files[0]["width"], files[0]["height"]
        )
        report = _worker(files, options)
    report["sources"] = [str(p.relative_to(project.root)) for p in paths]
    if args.json:
        print(json.dumps(report))
    else:
        for key, value in report.items():
            if key != "pairs":
                print(f"{key} = {json.dumps(value)}")
        for pair in report.get("pairs", []):
            print(
                f"Frame {pair['frame']} · {pair['direction']} · {pair.get('vector_px', pair.get('reason'))} · points {pair['points']}, background {pair['background_points']}"
            )
    return 0


def register(commands):
    group = commands.add_parser(
        "inspect",
        prog="cineyml inspect",
        syntax="COMMAND",
        description="Measure local motion, edit boundaries, sound and sync or verify a render receipt.",
    )
    actions = group.add_subparsers(dest="action", required=True)
    output = actions.add_parser(
        "output",
        prog="cineyml inspect output",
        syntax="[--cut ID | --approved ID] [--animatic] [--json]",
        description="Verify a full render and its receipt. Print both paths, byte counts and SHA-256 digests.",
    )
    cut = output.options.add_mutually_exclusive_group()
    cut.add_argument("--cut", metavar="ID", help="Working cut to check. Defaults to main.")
    cut.add_argument(
        "--approved",
        metavar="ID",
        help="Check the render for this recorded approval and its bound sources.",
    )
    output.options.add_argument(
        "--animatic", action="store_true", help="Check the full animatic instead of the film."
    )
    parser = actions.add_parser(
        "motion",
        prog="cineyml inspect motion",
        syntax="[VIDEO] [--shot ID] [--cut ID] [--region X Y W H] [--first N] [--end N] [--freeze N] [--expect DIRECTION] [--json]",
        description="Track source motion, camera movement, near-frozen intervals, black frames and luminance jumps.",
    )
    parser.add_argument("video", nargs="?")
    opts = parser.options
    opts.add_argument(
        "--shot",
        metavar="ID",
        help="Use the preview source and inspection defaults of this occurrence.",
    )
    opts.add_argument("--cut", metavar="ID", help="Cut for shot lookup. Defaults to main.")
    opts.add_argument(
        "--region",
        nargs=4,
        type=int,
        metavar=("X", "Y", "W", "H"),
        help="Track an initial rectangle in source pixels relative to the background. Omit for screen motion.",
    )
    opts.add_argument(
        "--expect",
        choices=DIRECTIONS,
        metavar="DIRECTION",
        help="Compare with left, right, up, down, diagonal or stationary. Does not fail or approve a take.",
    )
    opts.add_argument(
        "--first", type=int, metavar="N", help="First source frame. Defaults to zero."
    )
    opts.add_argument(
        "--end",
        type=int,
        metavar="N",
        help="Exclusive source frame. Default is the end of the video.",
    )
    opts.add_argument(
        "--freeze",
        type=int,
        metavar="N",
        help="Minimum frames to report a hold, at least two. Default is six.",
    )
    join = actions.add_parser(
        "join",
        prog="cineyml inspect join",
        syntax="LEFT RIGHT [--json]",
        description="Compare brightness and color distribution from the last frame to the next first frame.",
    )
    join.add_argument("left")
    join.add_argument("right")
    sound = actions.add_parser(
        "sound",
        prog="cineyml inspect sound",
        syntax="AUDIO [--window-ms N] [--silence-db DB] [--json]",
        description="Measure stereo levels, spectrum, sharp attacks and quiet ranges in a local recording.",
    )
    sync = actions.add_parser(
        "sync",
        prog="cineyml inspect sync",
        syntax="VIDEO AUDIO [--window-ms N] [--silence-db DB] [--json]",
        description="Compare source luma jumps with the nearest sharp audio attacks. Positive offsets mean audio is later.",
    )
    sync.add_argument("video")
    for p in (sound, sync):
        p.add_argument("audio")
        p.options.add_argument(
            "--window-ms",
            metavar="N",
            type=int,
            default=50,
            help="Window length in milliseconds, 10 to 1000. Default 50.",
        )
        p.options.add_argument(
            "--silence-db",
            metavar="DB",
            type=int,
            default=-60,
            help="Quiet threshold in dBFS, -119 to 0. Default -60.",
        )
    for p in (parser, join, sound, sync, output):
        p.options.add_argument(
            "--json", action="store_true", help="Print a machine-readable measurement report."
        )
        p.set_defaults(handler=execute)
