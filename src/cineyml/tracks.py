"""Zusätzliche Spuren und Ereignisse im Zeitraster der Hauptmontage."""

import re
from dataclasses import dataclass, field
from fractions import Fraction

from .cut import boundary
from .homography import Homography, homography
from .project.data import Field
from .sound import Track
from .sources import Source, number
from .timecode import seconds
from .timeline import _source

GROUPS = ("dialogue", "music", "ambience", "effects")


@dataclass
class Overlay:
    name: str
    source: Source
    first: int
    stop: int
    offset: Fraction
    width: int
    height: int
    x: int
    y: int
    rank: int
    opacity: float
    mask: object = None
    correction: object = None
    effects: list = field(default_factory=list)
    homography: Homography | None = None
    plane_start: int = 0


@dataclass
class Lane:
    name: str
    group: str
    tracks: list
    mix: dict


@dataclass
class Layout:
    video: list = field(default_factory=list)
    audio: list = field(default_factory=list)
    groups: dict = field(default_factory=dict)
    events: dict = field(default_factory=dict)
    anchors: dict = field(default_factory=dict)
    master: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)


def integer(row, key, default=0):
    if key not in row.value:
        return default
    value = row[key].value
    if type(value) is not int:
        row[key].fail("Expected an integer.")
    return value


def param(row, key, default, low, high):
    v = number(row, key, default, negative=True)
    if not low <= v <= high:
        row[key].fail(f"Value outside the range {low} to {high}.")
    return float(v)


def instant(row, key, cut, default=0):
    return seconds(row[key], cut.fps) if key in row.value else Fraction(default)


def source(project, row, picture=False):
    if ("file" in row.value) == ("asset" in row.value):
        row.fail("Specify exactly one source with file or asset.")
    ref = (
        row["file"]
        if "file" in row.value
        else Field({"asset": row.value["asset"]}, row.file, row.key)
    )
    if "file" in row.value:
        ref.text()
    resolver = project.resolver
    _source(project, resolver.catalog.assets, ref, picture=picture)
    result = resolver.resolve(ref, picture=picture)
    if "file" in row.value and not project.portable and resolver.catalog.registered(result.path):
        row.fail("Reference registered media through their asset.")
    return result


def _position(row, cut, events):
    if "event" not in row.value:
        return instant(row, "at", cut)
    if "at" in row.value:
        row.fail("Specify either at or event.")
    ref = row["event"]
    ref.fields(("occurrence", "id"), ("offset_frames",))
    key = ref["occurrence"].text(), ref["id"].text()
    if key not in events:
        ref.fail(f"Unknown event “{key[0]} · {key[1]}”.")
    return (events[key] + integer(ref, "offset_frames")) / cut.fps


def _interval(row, media, cut, events, notes, picture):
    position = _position(row, cut, events)
    offset = instant(row, "start", cut)
    available = (
        Fraction(str(media.media.duration))
        if media.media and media.media.duration and media.kind != "image"
        else None
    )
    loop = row["loop"].boolean() if "loop" in row.value else False
    if "duration" not in row.value and available is None:
        row.fail("Track needs a duration.")
    length = instant(row, "duration", cut, (available or 0) - offset)
    if (
        offset < 0
        or length <= 0
        or (
            available is not None
            and (offset >= available or (not loop and offset + length > available))
        )
    ):
        row.fail("Invalid source interval for track.")
    if position < 0 or position + length > cut.duration:
        notes.append(f"{row.file} · {row.key} – Trimmed at film boundaries.")
    rate = cut.fps if picture else cut.audio_fps
    first = boundary(position, rate)
    stop = boundary(position + length, rate)
    if first == stop:
        row.fail("Track shorter than one output unit.")
    shift = max(0, -first)
    return (
        max(0, first),
        min(cut.frames if picture else cut.samples, stop),
        offset + Fraction(shift, rate),
        loop,
        length,
        first,
    )


EFFECTS = {
    "echo": {"delay_ms": (150, 1, 90000), "decay": (0.35, 0, 1)},
    "reverb": {"delay_ms": (29, 1, 1000), "decay": (0.28, 0, 1)},
    "equalizer": {"hz": (1000, 1, 192000), "gain_db": (0, -60, 60), "q": (1, 0.01, 100)},
    "compressor": {
        "threshold": (0.1, 0.001, 1),
        "ratio": (4, 1, 20),
        "attack_ms": (10, 0.01, 2000),
        "release_ms": (100, 0.01, 9000),
    },
}


def _mix(row, cut, group, project):
    result = {}
    for k in ("volume", "pan"):
        if k not in row.value:
            continue
        ref = row[k]
        limits = (0, 8) if k == "volume" else (-1, 1)
        if not isinstance(ref.value, list):
            result[k] = [(0, param(row, k, 0, *limits))]
            continue
        curve = []
        for point in ref.items():
            point.fields(("time", "value"))
            pos = instant(point, "time", cut)
            if pos < 0 or pos > cut.duration or (curve and pos <= curve[-1][0]):
                point.fail("Specify curve points in ascending order in the film.")
            curve.append((float(pos), param(point, "value", 0, *limits)))
        if not curve:
            ref.fail("Empty curve.")
        result[k] = curve
    if "effects" in row.value and project.portable:
        from .effects import stack

        result["effects"] = stack(project, row["effects"], True)
    elif "effects" in row.value:
        result["effects"] = []
        for fx in row["effects"].items():
            fx.fields(("type",), ("enabled", *(k for values in EFFECTS.values() for k in values)))
            kind = fx["type"].text()
            if kind not in EFFECTS:
                fx.fail("Unknown audio effect.")
            fx.fields(("type",), ("enabled", *EFFECTS[kind]))
            enabled = fx["enabled"].boolean() if "enabled" in fx.value else True
            options = {k: param(fx, k, *values) for k, values in EFFECTS[kind].items()}
            if options.get("hz", 0) >= cut.audio_fps / 2:
                fx.fail("EQ frequency too high.")
            result["effects"].append(dict(type=kind, enabled=enabled, **options))
    if "duck" in row.value:
        duck = row["duck"]
        if group != "music":
            duck.fail("Dialogue ducking applies to music.")
        duck.fields(optional=tuple(EFFECTS["compressor"]))
        result["duck"] = {k: param(duck, k, *limits) for k, limits in EFFECTS["compressor"].items()}
    return result


def layout(project, cut, notes):
    result = Layout()
    for item in cut.placements:
        row = item.clip.shot.source
        if "events" in row.value:
            points = row["events"]
            if not isinstance(points.value, dict):
                points.fail("Expected event ID and time.")
            for key in points.value:
                from .tempo import events

                anchor, frame = events(points, key, item, cut)
                if not key.strip():
                    points[key].fail("Missing event ID.")
                result.anchors[(item.clip.shot.id, key)] = anchor
                result.events[(item.clip.shot.id, key)] = frame
    root = getattr(project, "layout", None)
    if not root:
        return result
    from .effects import stack

    root.fields(optional=("video", "audio", "groups", "master"))
    if "master" in root.value:
        root["master"].fields(optional=("effects", "volume", "pan"))
        result.master = _mix(root["master"], cut, "master", project)
    profile = project.manifest.value["render"]
    seen = set(GROUPS) | {"mix", "me"}

    def media_source(row, key, picture=False):
        media = source(project, row, picture)
        if media.status in {"open", "missing"}:
            result.issues.append(
                {"track": key, "status": media.status, "source": media.asset or row["file"].text()}
            )
        return media

    def name(row):
        value = row["id"].text()
        if (
            not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", value)
            or value in seen
            or value.startswith("shot-")
        ):
            row["id"].fail("Invalid, reserved or duplicate track ID.")
        seen.add(value)
        return value

    for row in root["video"].items() if "video" in root.value else []:
        row.fields(
            ("id",),
            (
                "file",
                "asset",
                "at",
                "start",
                "duration",
                "width",
                "height",
                "x",
                "y",
                "rank",
                "opacity",
                "homography",
                "mask",
                "color",
                "profile",
                "effects",
            ),
        )
        key = name(row)
        media = media_source(row, key, True)
        if media.status == "missing" and project.reporting:
            continue
        a, b, off, _, length, plane_start = _interval(row, media, cut, result.events, notes, True)
        w, h = (integer(row, k, profile[k]) for k in ("width", "height"))
        if min(w, h) < 1:
            row.fail("Invalid layer size.")
        from .finishing import correction, mask

        matte = mask(project, row, cut, off, a, b)
        grade = correction(project, row)
        plane = homography(row, length, cut.fps, w, h, layer=True)
        if b > a and media.path:
            result.video.append(
                Overlay(
                    key,
                    media,
                    a,
                    b,
                    off,
                    w,
                    h,
                    integer(row, "x"),
                    integer(row, "y"),
                    integer(row, "rank"),
                    param(row, "opacity", 1, 0, 1),
                    matte,
                    grade,
                    stack(project, row["effects"]) if "effects" in row.value else [],
                    plane,
                    plane_start,
                )
            )
    result.video.sort(key=lambda v: v.rank)
    settings = ("effects", "volume", "pan", "duck")
    if "groups" in root.value:
        groups = root["groups"]
        groups.fields(optional=GROUPS)
        for k in groups.value:
            groups[k].fields(optional=settings)
            result.groups[k] = _mix(groups[k], cut, k, project)
    for row in root["audio"].items() if "audio" in root.value else []:
        row.fields(("id", "group", "clips"), settings)
        key = name(row)
        group = row["group"].text()
        if group not in GROUPS:
            row["group"].fail("Invalid audio group.")
        clips = []
        for clip in row["clips"].items():
            clip.fields(
                optional=(
                    "at",
                    "event",
                    "file",
                    "asset",
                    "start",
                    "duration",
                    "loop",
                    "volume",
                    "effects",
                )
            )
            media = media_source(clip, key)
            if media.status == "missing" and project.reporting:
                continue
            a, b, off, loop, _, _ = _interval(clip, media, cut, result.events, notes, False)
            if b > a and media.path:
                clips.append(
                    Track(
                        media,
                        a,
                        b,
                        boundary(off, cut.audio_fps),
                        loop,
                        number(clip, "volume", 1),
                        0,
                        0,
                        effects=stack(project, clip["effects"], True)
                        if "effects" in clip.value
                        else [],
                    )
                )
        result.audio.append(Lane(key, group, clips, _mix(row, cut, group, project)))
    return result
