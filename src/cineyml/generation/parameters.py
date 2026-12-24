"""Finite numeric job controls shared by Csound and local picture generators."""

import math
import re
from fractions import Fraction

from ..commands import emit, leaf
from ..project.data import Field, ProjectError
from ..project.loader import open_project
from ..timecode import frames


def _name(key, field):
    if (
        not isinstance(key, str)
        or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,62}", key)
        or key in ("take", "duration_seconds", "clock", "frame_number")
        or key.startswith("CY_")
    ):
        field.fail(
            "Use a control name starting with a letter. CY_, clock, frame_number, duration_seconds and take are reserved."
        )


def number(field):
    value = field.value
    if type(value) not in (int, float) or not -1e100 <= value <= 1e100:
        field.fail("Expected a finite number between -1e100 and 1e100.")
    return value


def schema(program):
    if not isinstance(program.value, dict) or "controls" not in program.value:
        return None
    ref = program["controls"]
    if not isinstance(ref.value, dict):
        ref.fail("Expected a mapping of control names.")
    result = {}
    for name in ref.value:
        _name(name, ref)
        row = ref[name]
        data = row.fields(optional=("min", "max", "default"))
        spec = {k: number(row[k]) for k in data}
        if spec.get("min", -1e100) > spec.get("max", 1e100):
            row.fail("Invalid control range.")
        if "default" in spec:
            check(spec, row["default"])
        result[name] = spec
    return result


def check(spec, field):
    value = number(field)
    if not spec.get("min", -1e100) <= value <= spec.get("max", 1e100):
        field.fail("Control outside its declared range.")
    return value


def normalize(row, spec, fps):
    if not isinstance(row.value, dict):
        return check(spec, row)
    data = row.fields(optional=("points", "keyframes", "interpolation"))
    mode = data.get("interpolation", "linear")
    sequence = set(data) & {"keyframes", "points"}
    if mode not in ("linear", "smooth", "hold") or len(sequence) != 1:
        row.fail("Use keyframes and linear, smooth or hold interpolation.")
    items = row[sequence.pop()].items()
    if not 1 <= len(items) <= 4096:
        row.fail("Supply 1 to 4096 keyframes.")
    knots = []
    for p in items:
        fields = p.fields(("value",), ("frame", "time", "timecode"))
        if len(fields) != 2:
            p.fail("Choose exactly one frame, time or timecode.")
        if "time" in fields:
            t = Fraction(str(number(p["time"])))
        else:
            field = p["frame"] if "frame" in fields else p["timecode"]
            if type(field.value) is not (int if "frame" in fields else str):
                field.fail("Use a nonnegative frame or HH:MM:SS:FF timecode.")
            t = frames(field, fps) / fps
        if t < 0 or t > 1e9 or knots and float(t) <= knots[-1][0]:
            p.fail("Keyframes need increasing nonnegative times in the job.")
        knots.append([float(t), check(spec, p["value"])])
    return dict(interpolation=mode, points=knots)


def controls(project, job, program):
    limits = schema(program)
    params = job.value.get("parameters", {})
    if not isinstance(params, dict):
        job.fail("Specify parameters as a mapping.")
    result = {}
    for key in params:
        _name(key, job["parameters"])
        field = job["parameters"][key]
        if limits is not None and key not in limits:
            field.fail("Unknown program control.")
        result[key] = normalize(field, (limits or {}).get(key, {}), project.fps)
    for name, spec in (limits or {}).items():
        if name not in result:
            if "default" not in spec:
                job.fail(f"Missing control {name}.")
            result[name] = spec["default"]
    return result


def value_at(control, time):
    if not isinstance(control, dict):
        return control
    from bisect import bisect_right

    points = control["points"]
    i = bisect_right(points, float(time), key=lambda p: p[0])
    if not i:
        return points[0][1]
    if i == len(points) or control["interpolation"] == "hold":
        return points[i - 1][1]
    a, x = points[i - 1]
    b, y = points[i]
    u = (float(time) - a) / (b - a)
    if control["interpolation"] == "smooth":
        u = u * u * (3 - 2 * u)
    return x + (y - x) * u


def values(params, time):
    return {k: value_at(v, time) for k, v in params.items()}


def register(commands):
    leaf(
        commands,
        "parameters",
        "Inspect the values of local job controls at a time without executing a program.",
        "flight --frame 12 --json",
        inspect,
        [("id", "JOB-ID", "Local image, video or Csound job.")],
        [
            ("--frame N", "Zero-based frame in the job. Default zero.", dict(type=int)),
            ("--time SECONDS", "Seconds from the beginning of the job.", dict(type=float)),
            ("--timecode TIME", "Job timecode HH:MM:SS:FF at the project frame rate."),
        ],
    )


def inspect(args):
    from .model import Production

    project = open_project(args.project)
    project.metadata_only = project.portable
    model = Production(project)
    job = model.entry("job", args.id)
    op = job.value["operation"]
    if op not in ("sound.synthesize", "image.render", "video.render"):
        job.fail("Choose a local program job.")
    if sum(a is not None for a in (args.frame, args.time, args.timecode)) > 1:
        raise ProjectError("Choose only one time selector.")
    frame = args.frame if args.frame is not None else 0
    if args.timecode is not None:
        frame = frames(Field(args.timecode, "--timecode"), project.fps)
    time = args.time if args.time is not None else float(frame / project.fps)
    if time < 0 or not math.isfinite(time):
        raise ProjectError("Use a finite nonnegative job time.")
    request = model.request(args.id)
    params = request["synthesis_parameters" if op == "sound.synthesize" else "render_parameters"]
    return emit(
        args,
        dict(job=args.id, fps=str(project.fps), time_seconds=time, values=values(params, time)),
    )
