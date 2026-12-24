"""Sichtungsgrenzen im Zeitraster der vollständigen Schnittfassung."""

import re
from dataclasses import dataclass
from fractions import Fraction

from ..cut import Cut, boundary
from ..project.data import Field, ProjectError
from ..timecode import frames


@dataclass(frozen=True)
class Window:
    first_frame: int
    end_frame: int
    first_sample: int
    end_sample: int
    width: int
    height: int
    fps: Fraction

    @property
    def frames(self):
        return self.end_frame - self.first_frame

    @property
    def samples(self):
        return self.end_sample - self.first_sample

    @property
    def duration(self):
        return self.frames / self.fps


def _decimal(value, option):
    if not re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,15})?", value):
        raise ProjectError(f"{option} expects nonnegative decimal numbers with a decimal point.")
    return Fraction(value)


def _passages(cut, field, name, index):
    groups = []
    active = False
    for item in cut.placements:
        clip = item.clip
        key = clip.shot.scene if field == "scene" else clip.direction.sequence
        if key == name:
            if active:
                groups[-1] = (groups[-1][0], item.end_frame)
            else:
                groups.append((item.first_frame, item.end_frame))
        active = key == name
    if not groups:
        raise ProjectError(f"No passage for --{field} “{name}” in the edit.")
    if index is None and len(groups) == 1:
        return groups[0]
    if index is not None and re.fullmatch("[0-9]{1,12}", index) and 1 <= int(index) <= len(groups):
        return groups[int(index) - 1]
    options = ", ".join(f"{i} [{a}, {b})" for i, (a, b) in enumerate(groups, 1))
    raise ProjectError(
        f"For “{name}” select --passage. Available zero-based frame ranges, end exclusive · {options}."
    )


def select(
    cut: Cut,
    profile,
    *,
    shot=None,
    scene=None,
    sequence=None,
    interval=None,
    passage=None,
    scale=None,
) -> Window:
    if passage is not None and scene is None and sequence is None:
        raise ProjectError("--passage requires --scene or --sequence.")
    first, end = 0, cut.frames
    if shot is not None:
        for item in cut.placements:
            if item.clip.shot.id == shot:
                first, end = item.first_frame, item.end_frame
                break
        else:
            raise ProjectError(f"Unknown shot “{shot}”.")
    elif scene is not None:
        first, end = _passages(cut, "scene", scene, passage)
    elif sequence is not None:
        first, end = _passages(cut, "sequence", sequence, passage)
    elif interval is not None:

        def instant(v):
            if ":" in v or re.fullmatch(r"[0-9]{1,15}f", v):
                return (
                    frames(
                        Field(
                            int(v[:-1]) if v.endswith("f") and ":" not in v else v,
                            "Command line",
                            "--range",
                        ),
                        cut.fps,
                    )
                    / cut.fps
                )
            return _decimal(v, "--range")

        a, b = map(instant, interval)
        first, end = boundary(a, cut.fps), boundary(b, cut.fps)
        if b > cut.duration or first >= end:
            raise ProjectError("--range must be in the film and contain at least one frame.")
    factor = _decimal(scale, "--scale") if scale is not None else Fraction(1)
    w, h = profile["width"] * factor, profile["height"] * factor
    if not 0 < factor <= 1 or w.denominator != 1 or h.denominator != 1:
        raise ProjectError(
            "--scale needs a factor above 0 and at most 1 with whole-pixel dimensions."
        )
    start = boundary(first / cut.fps, cut.audio_fps)
    stop = boundary(end / cut.fps, cut.audio_fps)
    if stop <= start:
        raise ProjectError("Section contains no audio samples.")
    return Window(first, end, start, stop, int(w), int(h), cut.fps)
