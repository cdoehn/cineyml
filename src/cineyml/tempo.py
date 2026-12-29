"""Exakte stückweise lineare Zuordnung zwischen Quell- und Wiedergabezeit."""

from dataclasses import dataclass
from fractions import Fraction

from .sources import number
from .timecode import seconds


@dataclass(frozen=True)
class Segment:
    start: Fraction
    end: Fraction
    rate: Fraction
    first: Fraction
    stop: Fraction


def mapping(row, start, length, fps, kind):
    if "speed" not in row.value:
        return ()
    ref = row["speed"]
    if kind != "video" or length is None:
        ref.fail("Speed requires a bounded video section.")
    end = start + length
    if isinstance(ref.value, list):
        entries = []
        for item in ref.items():
            item.fields(("until", "rate"))
            entries.append((seconds(item["until"], fps), number(item, "rate")))
    else:
        entries = [(end, number(row, "speed"))]
    segments = []
    first = Fraction(0)
    for until, rate in entries:
        if not Fraction(1, 16) <= rate <= 16 or not start < until <= end:
            ref.fail("Use increasing source positions and speeds from 1/16 to 16.")
        stop = first + (until - start) / rate
        if (stop - first) * fps < 1:
            ref.fail("Speed segment shorter than one output frame.")
        segments.append(Segment(start, until, rate, first, stop))
        start, first = until, stop
    if not segments or start != end:
        ref.fail("Speed curve must finish exactly at the source end.")
    return tuple(segments)


def frame_mapping(row, media, fps):
    from itertools import groupby

    from .media import count_frames

    ref = row["frame_map"]
    if media.kind != "video" or not media.media or not media.media.frame_rate:
        ref.fail("An explicit frame map needs an available video at a known frame rate.")
    if row.value.get("video_audio") or set(row.value) & {"speed", "duration", "start", "end"}:
        ref.fail("A frame map replaces source timing. Use independent audio.")
    indices = ref.value
    if (
        not isinstance(indices, list)
        or not indices
        or any(type(n) is not int or n < 0 for n in indices)
        or indices != sorted(indices)
    ):
        ref.fail("Use a nonempty, nondecreasing list of zero-based source frame indices.")
    if indices[-1] >= (media.media.frame_count or count_frames(media.path)):
        ref.fail("Selected frame is outside the video.")
    first = Fraction()
    segments = []
    rate = media.media.frame_rate
    for index, group in groupby(indices):
        duration = sum(1 for _ in group) / fps
        segments.append(
            Segment(
                index / rate, (index + 1) / rate, 1 / (rate * duration), first, first + duration
            )
        )
        first += duration
    return tuple(segments)


def playback(clip, t):
    for seg in clip.tempo:
        if seg.start <= t < seg.end:
            return seg.first + (t - seg.start) / seg.rate
    if not clip.tempo and clip.source_start <= t < clip.source_start + clip.duration:
        return t - clip.source_start
    return None


def source_time(clip, t):
    for seg in clip.tempo:
        if t < seg.stop:
            return seg.start + (t - seg.first) * seg.rate
    return clip.tempo[-1].end if clip.tempo else clip.source_start + t


def events(points, key, item, cut):
    from .cut import boundary

    point = points[key]
    anchor = "shot"
    if isinstance(point.value, dict) and "bind" in point.value:
        point.fields(("bind", "time"))
        anchor = point["bind"].text()
        point = point["time"]
    time = seconds(point, cut.fps)
    if anchor == "film":
        pos = time
        if not 0 <= time < cut.duration or boundary(time, cut.fps) >= cut.frames:
            point.fail("Film event outside the cut.")
    else:
        if anchor not in ("source", "shot"):
            point.fail("Binding must be shot, source or film.")
        local = playback(item.clip.original or item.clip, time) if anchor == "source" else time
        if (
            local is None
            or local < 0
            or local >= item.clip.duration
            or boundary(item.start + local, cut.fps) >= item.end_frame
        ):
            point.fail("Event outside the shot or source interval.")
        pos = item.start + local
    return anchor, boundary(pos, cut.fps)


def pts(clip):
    result = "0"
    for seg in reversed(clip.tempo):
        delta = float(seg.start - clip.source_start)
        result = f"if(gte(PTS*TB,{delta:.12g}),{float(seg.first):.12g}+(PTS*TB-{delta:.12g})/{float(seg.rate):.12g},{result})"
    return "setpts='(" + result + ")/TB'"
