"""Schnittangaben in der Bildrate der aktuellen Fassung. Kein Drop-Frame."""

import re
from decimal import Decimal
from fractions import Fraction

from .project.data import Field


def rate(fps):
    return max(1, round(fps))


def frames(value: Field, fps: Fraction):
    v = value.value
    if type(v) is int and v >= 0:
        return v
    if isinstance(v, str) and re.fullmatch(r"[0-9]{2,6}:[0-5][0-9]:[0-5][0-9]:[0-9]{2,6}", v):
        h, m, s, f = map(int, v.split(":"))
        if f < rate(fps):
            return ((h * 60 + m) * 60 + s) * rate(fps) + f
    value.fail("Unzulässige Framenummer oder ungültiger Zeitcode HH:MM:SS:FF.")


def code(frame, fps):
    seconds, f = divmod(frame, rate(fps))
    hours, tail = divmod(seconds, 3600)
    minutes, s = divmod(tail, 60)
    return f"{hours:02}:{minutes:02}:{s:02}:{f:02}"


def seconds(field: Field, fps):
    if isinstance(field.value, dict):
        field.fields(("frame",))
        return frames(field["frame"], fps) / Fraction(fps)
    if isinstance(field.value, str):
        return frames(field, fps) / Fraction(fps)
    if type(field.value) not in (Fraction, int, float, Decimal):
        field.fail("Erwarte Sekunden, frame oder Zeitcode.")
    return Fraction(str(field.value))


def normalize(row: Field, fps):
    data = dict(row.value)
    for k in ("start", "end", "duration", "at", "before", "fade_in", "fade_out", "time"):
        if k in data and isinstance(data[k], (dict, str)):
            data[k] = seconds(row[k], fps)
    for k in ("transition", "audio_transition", "shake", "l_cut", "j_cut", "motion"):
        if isinstance(data.get(k), dict):
            data[k] = normalize(row[k], fps).value
    for k in ("sfx", "ambience", "keyframes"):
        if isinstance(data.get(k), list):
            data[k] = [
                normalize(f, fps).value if isinstance(f.value, dict) else f.value
                for f in row[k].items()
            ]
    return Field(data, row.file, row.key)
