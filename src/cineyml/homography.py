"""Planar, source-to-canvas projection. Times are local to the picture, never the decoder."""

import math
import re
from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from .project.data import ProjectError
from .timecode import seconds

UNIT = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
POSE = dict(x=0.0, y=0.0, scale=1.0, pitch=0.0, yaw=0.0, roll=0.0, distance=2.0)
Point = tuple[float, float]


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])


def _pose(values, aspect):
    dx, dy, scale, pitch, yaw, roll, distance, px, py = values
    p, y, r = map(math.radians, (pitch, yaw, roll))
    cp, sp, cy, sy, cr, sr = (
        math.cos(p),
        math.sin(p),
        math.cos(y),
        math.sin(y),
        math.cos(r),
        math.sin(r),
    )
    for u, v in UNIT:
        x, h = (u - px) * scale, (v - py) * scale / aspect
        z = x * sy + h * sp * cy
        if distance + z <= 1e-7 * distance:
            raise ValueError("The plane reaches or crosses the camera.")
        a, b = x * cy - h * sp * sy, h * cp
        k = distance / (distance + z)
        yield px + dx + k * (a * cr - b * sr), py + dy + aspect * k * (a * sr + b * cr)


@dataclass(frozen=True)
class Projection:
    corners: tuple[Point, ...]
    matrix: tuple[tuple[float, float, float], ...]

    def map(self, x, y):
        a, b, c = (row[0] * x + row[1] * y + row[2] for row in self.matrix)
        if c <= 1e-8:
            raise ValueError("The projection horizon intersects the sampling border.")
        return a / c, b / c


def _solve(points):
    # The homogeneous weight at each corner is proportional to the signed
    # area of the opposite triangle. This avoids an ill-conditioned 8x8 solve.
    ring = points + points
    weights = [_cross(*ring[i : i + 3]) for i in range(1, 5)]
    extent = max(math.dist(a, b) for a, b in zip(points, ring[1:]))
    if min(weights) <= 1e-8 * max(1.0, extent**2):
        raise ValueError(
            "Expected a convex clockwise quadrilateral without crossing or nearly singular edges."
        )
    a, b, _, d = points
    s, t = weights[1] / weights[0], weights[3] / weights[0]
    return Projection(
        points,
        (
            (s * b[0] - a[0], t * d[0] - a[0], a[0]),
            (s * b[1] - a[1], t * d[1] - a[1], a[1]),
            (s - 1, t - 1, 1.0),
        ),
    )


def _pair(field):
    if len(field.items()) != 2:
        field.fail("Expected a pair of numbers.")
    return _value(field[0]), _value(field[1])


def _value(field):
    v = field.value
    if type(v) not in (int, float, Decimal, Fraction) or not -1e6 <= v <= 1e6:
        field.fail("Expected a finite number between -1000000 and 1000000.")
    return float(v)


def _values(data, mode):
    if mode == "corners":
        if len(data.items()) != 4:
            data.fail("Expected four destination corners in clockwise order.")
        return tuple(v for point in data.items() for v in _pair(point))
    row = data.fields(optional=(*POSE, "pivot"))
    props = {key: _value(data[key]) if key in row else default for key, default in POSE.items()}
    if min(props["scale"], props["distance"]) <= 0:
        data.fail("Scale and camera distance must be positive.")
    if max(abs(props["pitch"]), abs(props["yaw"])) >= 90:
        data.fail("Pitch and yaw must be strictly between -90 and 90 degrees.")
    pivot = _pair(data["pivot"]) if "pivot" in row else (0.5, 0.5)
    if not all(0 <= v <= 1 for v in pivot):
        data.fail("Pivot coordinates must be between 0 and 1.")
    return (*props.values(), *pivot)


@dataclass(frozen=True)
class Homography:
    name: str
    width: int
    height: int
    mode: str
    fill: str | None
    times: tuple[Fraction, ...]
    keys: tuple[tuple[float, ...], ...]

    @property
    def neutral(self):
        if self.fill not in (None, "000000"):
            return False
        if self.mode == "corners":
            return all(key == (0, 0, 1, 0, 1, 1, 0, 1) for key in self.keys)
        return all(key[:6] == (0, 0, 1, 0, 0, 0) for key in self.keys)

    def values(self, at):
        i = bisect_right(self.times, at)
        if i == 0 or i == len(self.times):
            return self.keys[max(0, i - 1)]
        a, b = self.times[i - 1 : i + 1]
        f = float((at - a) / (b - a))
        return tuple(
            (1 - f) * x + f * y for x, y in zip(self.keys[i - 1], self.keys[i], strict=True)
        )

    def at(self, at):
        values = self.values(at)
        try:
            if self.mode == "pose":
                corners = tuple(_pose(values, self.width / self.height))
            else:
                corners = tuple(zip(values[::2], values[1::2]))
            if any(abs(v) > 1e6 for corner in corners for v in corner):
                raise ValueError("Projected coordinates exceed the supported range.")
            result = _solve(corners)
            # Guard the filter's transparent sampling border as well as the visible area.
            for u, v in UNIT:
                result.map(u + (2 * u - 0.5) / self.width, v + (2 * v - 0.5) / self.height)
            return result
        except ValueError as exc:
            raise ProjectError(f"Homography “{self.name}” at {float(at):.9g} s — {exc}") from exc

    def check_frames(self, first, count, fps):
        # Outside the animation the validated end poses hold. This matters for
        # short moves inside long clips and for repeated section renders.
        start = max(first, math.floor(self.times[0] * fps) + 1)
        end = min(first + count, math.ceil(self.times[-1] * fps))
        for frame in range(start, end):
            self.at(Fraction(frame, fps))

    def validate(self):
        for t in self.times:
            self.at(t)
        if self.mode != "corners":
            return
        # For linearly moving corners each signed area is quadratic. Check its
        # interior minimum even when the collapse falls between output frames.
        for start, end in zip(self.times, self.times[1:]):
            rings = []
            for at in (start, (start + end) / 2, end):
                pts = self.at(at).corners
                rings.append(pts + pts[:2])
            for i in range(4):
                a, m, b = (_cross(*p[i : i + 3]) for p in rings)
                quadratic = 2 * (a + b - 2 * m)
                if quadratic > 0:
                    u = (a - b + quadratic) / (2 * quadratic)
                    if 0 < u < 1:
                        self.at(start + (end - start) * Fraction(u))


def homography(row, duration, fps, width, height, *, layer=False):
    if "homography" not in row.value:
        return None
    field = row["homography"]
    name = row.value.get("occurrence", row.value["id"])
    data = field.fields(
        optional=("corners", "pose", "keyframes", "interpolation", *(() if layer else ("fill",)))
    )
    if data.get("interpolation", "linear") != "linear":
        field["interpolation"].fail("Only linear interpolation is supported.")
    if len(data.keys() & {"corners", "pose", "keyframes"}) != 1:
        field.fail("Choose exactly one of corners, pose or keyframes.")
    fill = None if layer else data.get("fill", "000000")
    if not layer and (not isinstance(fill, str) or not re.fullmatch("[a-fA-F0-9]{6}", fill)):
        field.fail("Expected a quoted six-digit RGB fill.")
    animated = "keyframes" in data
    frames = field["keyframes"].items() if animated else [field]
    if not frames:
        field.fail("At least one homography keyframe is required.")
    times, keys = [], []
    mode = None
    for frame in frames:
        if animated:
            frame.fields(("time",), ("pose", "corners"))
        at = seconds(frame["time"], fps) if animated else Fraction(0)
        if not 0 <= at <= duration or (times and at <= times[-1]):
            frame.fail(f"Homography “{name}” needs strictly increasing times within the clip.")
        if times and float(at * fps + 1) == float(times[-1] * fps + 1):
            frame.fail(
                f"Homography “{name}” has times too close to distinguish at the output rate."
            )
        kinds = frame.value.keys() & {"pose", "corners"}
        if len(kinds) != 1 or mode and mode not in kinds:
            frame.fail("Use only corners or only pose throughout a homography.")
        mode = next(iter(kinds))
        try:
            keys.append(_values(frame[mode], mode))
        except ProjectError as exc:
            raise ProjectError(f"Homography “{name}” at {float(at):.9g} s — {exc}") from exc
        times.append(at)
    result = Homography(name, width, height, mode, fill, tuple(times), tuple(keys))
    result.validate()
    return result
