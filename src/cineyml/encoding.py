"""One MP4 policy for final renders, previews, review copies and cache assembly."""

import re
from fractions import Fraction

from .commands import emit, group, leaf
from .project.data import Field, ProjectError
from .project.loader import open_project

PRESETS = "ultrafast superfast veryfast faster fast medium slow slower veryslow".split()
PURPOSES = ("preview", "film", "animatic", "review")


def rate(value):
    match = re.fullmatch(r"([1-9][0-9]{0,9})([kM]?)", str(value))
    if not match:
        raise ProjectError("Use a positive integer rate in bits, or k or M, for example 3M.")
    result = int(match[1]) * {"": 1, "k": 1000, "M": 1000000}[match[2]]
    if result > 2147483647:
        raise ProjectError("Rate exceeds the encoder limit.")
    return result


def configuration(data):
    Field(data, "encoding").fields(optional=("profiles", "defaults"))
    defaults = data.get("defaults", {})
    profiles = data.get("profiles", {})
    Field(defaults, "encoding.defaults").fields(optional=PURPOSES)
    if not isinstance(profiles, dict):
        raise ProjectError("Expected named encoding profiles.")
    for name, row in profiles.items():
        ref = Field(row, "encoding.profiles", name)
        ref.fields(optional=("scale", "video", "audio"))
        if "video" in row:
            ref["video"].fields(
                optional=("codec", "preset", "crf", "bitrate", "maxrate", "bufsize")
            )
        if "audio" in row:
            ref["audio"].fields(optional=("codec", "bitrate"))
        resolve(data, "film", name)
    for name in defaults.values():
        if not isinstance(name, str) or name not in profiles:
            raise ProjectError("Unknown default encoding profile.")
    return data


def resolve(data, purpose, name=None, override=None):
    name = name or data.get("defaults", {}).get(purpose)
    profiles = data.get("profiles", {})
    if name and name not in profiles:
        raise ProjectError(f"Unknown encoding profile {name}.")
    quick = purpose == "preview"
    values = dict(
        scale="0.5" if quick else "1",
        video_codec="libx264",
        audio_codec="aac",
        preset="ultrafast" if quick else "veryfast",
        crf=30 if quick else 18,
        audio_bitrate=96000 if quick else 192000,
    )
    row = profiles.get(name, {})
    video = row.get("video", {})
    audio = row.get("audio", {})
    base = {("video_" + k if k in ("bitrate", "codec") else k): v for k, v in video.items()}
    base.update({"audio_" + k: v for k, v in audio.items()})
    if "scale" in row:
        base["scale"] = row["scale"]
    for change in (base, override or {}):
        if "video_bitrate" in change and "crf" in change:
            raise ProjectError("Choose CRF or video bitrate, not both.")
        if "video_bitrate" in change:
            values.pop("crf", None)
        if "crf" in change:
            values.pop("video_bitrate", None)
        if (
            ("maxrate" in change) != ("bufsize" in change)
            or change.get("no_vbv")
            and "maxrate" in change
        ):
            raise ProjectError("Use both --maxrate and --bufsize or --no-vbv.")
        if change.get("no_vbv"):
            for key in ("maxrate", "bufsize"):
                values.pop(key, None)
        values.update({k: v for k, v in change.items() if k != "no_vbv"})
    values["scale"] = str(values["scale"])
    if (
        not re.fullmatch(r"[01](?:\.\d{1,15})?", values["scale"])
        or not 0 < Fraction(values["scale"]) <= 1
    ):
        raise ProjectError("Use an encoding scale above zero and at most one.")
    if "crf" in values and (type(values["crf"]) is not int or not 0 <= values["crf"] <= 51):
        raise ProjectError("Use an integer CRF from 0 to 51.")
    if (
        values["preset"] not in PRESETS
        or values["video_codec"] != "libx264"
        or values["audio_codec"] != "aac"
    ):
        raise ProjectError("MP4 requires libx264, AAC and a valid x264 speed preset.")
    for key in ("video_bitrate", "maxrate", "bufsize", "audio_bitrate"):
        if key in values:
            values[key] = rate(values[key])
    if (
        values.get("maxrate", 2147483647) < values.get("video_bitrate", 0)
        or values.get("crf") == 0
        and "maxrate" in values
    ):
        raise ProjectError("Incompatible bitrate or lossless settings for VBV.")
    if not 8000 <= values["audio_bitrate"] <= 512000:
        raise ProjectError("AAC bitrate must be between 8k and 512k.")
    return dict(values, profile=name, purpose=purpose)


def video_args(settings):
    args = ["-preset", settings["preset"]]
    if "crf" in settings:
        args += ["-crf", str(settings["crf"])]
    else:
        args += ["-b:v", str(settings["video_bitrate"])]
    if "maxrate" in settings:
        args += ["-maxrate", str(settings["maxrate"]), "-bufsize", str(settings["bufsize"])]
    return args


def run(args):
    from . import edit
    from .generation.ledger import locked
    from .project.paths import resolve as path

    project = open_project(args.project)
    with locked(project):
        p = path(project.root, Field("cineyml.yml", "encoding"))
        old = p.read_bytes()
        doc = edit._document(old.decode(), p.name)
        cfg = doc.setdefault("encoding", {})
        if args.operation == "encoding list":
            return emit(
                args,
                dict(
                    defaults=cfg.get("defaults", {}),
                    profiles=list(cfg.get("profiles", {})),
                    builtins={k: resolve({}, k) for k in PURPOSES},
                    presets=PRESETS,
                ),
            )
        if args.operation == "encoding describe":
            return emit(
                args,
                resolve(edit.load_yaml(None, p.name, text=edit._dump(cfg)).value, "film", args.id),
            )
        profiles = cfg.setdefault("profiles", {})
        args.field = None
        if args.operation == "encoding set":
            update = edit._patch(project, args)
            cur = profiles.setdefault(args.id, {})
            for k, v in update.items():
                if k in ("video", "audio") and isinstance(v, dict):
                    target = cur.setdefault(k, {})
                    if "crf" in v:
                        target.pop("bitrate", None)
                    if "bitrate" in v:
                        target.pop("crf", None)
                    target.update(v)
                else:
                    cur[k] = v
        elif args.operation == "encoding remove":
            if args.id not in profiles:
                raise ProjectError("Unknown encoding profile.")
            del profiles[args.id]
        else:
            cfg.setdefault("defaults", {})[args.purpose] = args.id
        text = edit._dump(doc)
        open_project(args.project, proposed={p: text})
        if not args.dry_run:
            edit._commit(project, {p: text}, {p: old})
        return emit(args, dict(dry_run=args.dry_run, encoding=cfg))


def register(commands):
    enc = group(commands, "encoding", "Manage MP4 profiles in cineyml.yml without rendering.")
    name = ("id", "NAME", "Project encoding profile name.")
    dry = ("--dry-run", "Validate and print the proposed change without saving.")
    leaf(enc, "list", "List profiles, built-in settings and x264 speed presets.", "--json", run)
    leaf(
        enc,
        "describe",
        "Show effective film settings for a named profile.",
        "quick --json",
        run,
        [name],
    )
    leaf(
        enc,
        "set",
        "Create or update a profile from a YAML fragment.",
        "quick --file - --dry-run",
        run,
        [name],
        [("--file PATH", "Project file or - for stdin.", dict(required=True)), dry],
    )
    leaf(enc, "remove", "Remove an unused profile.", "quick --dry-run", run, [name], [dry])
    leaf(
        enc,
        "default",
        "Set the default for film, preview, animatic or review.",
        "preview quick --dry-run",
        run,
        [("purpose", "PURPOSE", "Choose film, preview, animatic or review."), name],
        [dry],
    )


def flags(movie):
    for key, metavar, helptext in [
        (
            "--preview",
            None,
            "Write a separate fast review at half scale, CRF 30, ultrafast and AAC 96k by default.",
        ),
        ("--encode-profile", "NAME", "Choose a named MP4 profile for this invocation."),
        ("--crf", "N", "Constant quality 0 to 51. Lower is better, zero is lossless H.264."),
        (
            "--video-bitrate",
            "RATE",
            "Average video rate in bits/s or k or M. Replaces inherited CRF.",
        ),
        ("--maxrate", "RATE", "Cap the video rate with a matching buffer size."),
        ("--bufsize", "SIZE", "VBV buffer in bits or k or M. Requires --maxrate."),
        ("--no-vbv", None, "Clear inherited video buffer constraints."),
        ("--preset", "NAME", "libx264 speed from ultrafast to veryslow."),
        ("--audio-bitrate", "RATE", "AAC bitrate in bits/s or k or M."),
        ("--video-codec", "CODEC", "MP4 video codec. Currently libx264."),
        ("--audio-codec", "CODEC", "MP4 audio codec. Currently aac."),
        ("--dry-run", None, "Resolve dimensions and settings without encoding or publishing."),
        (
            "--json",
            None,
            "Print the effective settings, target, time window and frame count as JSON.",
        ),
    ]:
        movie.syntax += f" [{key}" + (f" {metavar}" if metavar else "") + "]"
        movie.options.add_argument(
            key,
            help=helptext,
            **(
                dict(metavar=metavar, type=int if key == "--crf" else str)
                if metavar
                else dict(action="store_true")
            ),
        )
