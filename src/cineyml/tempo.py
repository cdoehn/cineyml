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
        ref.fail("Tempo benötigt einen bestimmten Videoabschnitt.")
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
            ref.fail("Abschnitte aufsteigend im Quellbereich mit Tempo 1/16 bis 16 angeben.")
        stop = first + (until - start) / rate
        if (stop - first) * fps < 1:
            ref.fail("Tempoabschnitt kürzer als ein Ausgabebild.")
        segments.append(Segment(start, until, rate, first, stop))
        start, first = until, stop
    if not segments or start != end:
        ref.fail("Die Tempokurve muss genau am Quellende schließen.")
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
            point.fail("Filmereignis außerhalb der Fassung.")
    else:
        if anchor not in ("source", "shot"):
            point.fail("Bindung muss shot, source oder film sein.")
        local = playback(item.clip, time) if anchor == "source" else time
        if (
            local is None
            or local < 0
            or local >= item.clip.duration
            or boundary(item.start + local, cut.fps) >= item.end_frame
        ):
            point.fail("Ereignis liegt außerhalb des Shots oder Quellbereichs.")
        pos = item.start + local
    return anchor, boundary(pos, cut.fps)


def pts(clip):
    result = "0"
    for seg in reversed(clip.tempo):
        delta = float(seg.start - clip.source_start)
        result = f"if(gte(PTS*TB,{delta:.12g}),{float(seg.first):.12g}+(PTS*TB-{delta:.12g})/{float(seg.rate):.12g},{result})"
    return "setpts='(" + result + ")/TB'"
