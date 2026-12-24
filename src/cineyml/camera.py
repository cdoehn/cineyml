"""Kameraparameter in Pixeln der Zielauflösung und Zeiten relativ zum Shot."""

from dataclasses import dataclass
from fractions import Fraction

from .project.data import Field
from .sources import number


@dataclass(frozen=True)
class Keyframe:
    time: Fraction
    zoom: Fraction
    anchor_x: Fraction
    anchor_y: Fraction
    x: Fraction
    y: Fraction


@dataclass(frozen=True)
class Shake:
    start: Fraction
    end: Fraction
    strength: Fraction
    fps: Fraction
    seed: int


@dataclass(frozen=True)
class Camera:
    keys: tuple[Keyframe, ...]
    shake: Shake | None

    def position(self, at: Fraction):
        """Die reine Fahrt vor dem zusätzlichen Versatz auswerten."""
        if at <= self.keys[0].time:
            return self.keys[0]
        for left, right in zip(self.keys, self.keys[1:]):
            if at <= right.time:
                factor = (at - left.time) / (right.time - left.time)
                return Keyframe(
                    at,
                    *(
                        getattr(left, k) * (1 - factor) + getattr(right, k) * factor
                        for k in ("zoom", "anchor_x", "anchor_y", "x", "y")
                    ),
                )
        return self.keys[-1]


def _anchor(field, key):
    result = number(field, key, Fraction(1, 2))
    if result > 1:
        field[key].fail("An anchor must be between 0 and 1.")
    return result


def _zoom(field, key, default=1):
    value = number(field, key, default)
    if value <= 0:
        field[key].fail("Zoom must be positive.")
    return value


def _keys(data: Field, duration: Fraction):
    if "keyframes" in data.value:
        previous = None
        if not data.value["keyframes"]:
            data["keyframes"].fail("At least one keyframe is required.")
        for frame in data["keyframes"].items():
            time = number(frame, "time")
            if time > duration or (previous is not None and time <= previous):
                frame["time"].fail("Keyframe times must increase strictly within the shot.")
            previous = time
            yield Keyframe(
                time,
                _zoom(frame, "zoom"),
                _anchor(frame, "anchor_x"),
                _anchor(frame, "anchor_y"),
                number(frame, "x", negative=True),
                number(frame, "y", negative=True),
            )
        return
    zoom = _zoom(data, "zoom_start")
    speed = number(data, "zoom_speed", negative=True)
    lo = _zoom(data, "zoom_min") if "zoom_min" in data.value else None
    hi = _zoom(data, "zoom_max") if "zoom_max" in data.value else None
    if lo and hi and lo > hi:
        data.fail("zoom_min exceeds zoom_max.")
    times = {Fraction(0), duration}
    for limit in (lo, hi):
        if speed and limit and 0 < (crossing := (zoom - limit) / speed) < duration:
            times.add(crossing)
    for t in sorted(times):
        z = zoom - t * speed
        if lo:
            z = max(lo, z)
        if hi:
            z = min(hi, z)
        if z <= 0:
            data.fail("Zoom reaches a nonpositive value.")
        offsets = [
            number(data, f"move_{axis}_start", negative=True)
            + t * number(data, f"move_{axis}_speed", negative=True)
            for axis in ("x", "y")
        ]
        yield Keyframe(t, z, _anchor(data, "anchor_x"), _anchor(data, "anchor_y"), *offsets)


def camera(row: Field, duration: Fraction) -> Camera | None:
    if "motion" not in row.value and "shake" not in row.value:
        return None
    motion = row["motion"] if "motion" in row.value else Field({}, row.file, row.key)
    keys = tuple(_keys(motion, duration))
    shake = None
    if "shake" in row.value:
        s = row["shake"]
        start = number(s, "start")
        length = number(s, "duration", duration - start)
        fps = number(s, "fps", 25)
        seed = s.value.get("seed", 1234)
        if type(seed) is not int:
            s["seed"].fail("Expected an integer.")
        if not fps:
            s["fps"].fail("Frequency must be positive.")
        if length <= 0 or start >= duration:
            s.fail("Shake needs a positive duration within the shot.")
        shake = Shake(start, min(start + length, duration), number(s, "strength", 8), fps, seed)
    return Camera(keys, shake)
