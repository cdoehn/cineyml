"""Oriented source geometry shared by review, CLI inspection and the renderer."""

from fractions import Fraction

from .project.data import Field, ProjectError

KEYS = ("rect", "units", "focus", "fit", "background")


def validate(row):
    d = row.value
    if d.get("fit", "cover") not in ("cover", "contain"):
        row.fail("Use cover or contain.")
    if "rect" in d and "focus" in d or "units" in d and "rect" not in d:
        row.fail("Choose a focus or a rectangle with optional units.")
    if "rect" in d:
        p = row["rect"].items()
        if len(p) != 4 or d.get("units", "normalized") not in ("normalized", "pixels"):
            row.fail("Expected x,y,width,height in normalized units or pixels.")
        for item in p:
            if type(item.value) not in (int, float) or not 0 <= item.value <= 1_000_000:
                item.fail("Expected a finite nonnegative coordinate.")
        if not p[2].value or not p[3].value:
            row.fail("Empty rectangle.")
    if "focus" in d:
        keys = row["focus"].items()
        if not 1 <= len(keys) <= 128:
            row.fail("Use 1 through 128 focus points.")
        last = -1
        for key in keys:
            k = key.fields(("frame", "x", "y"), ("zoom", "easing"))
            if type(k["frame"]) is not int or not last < k["frame"] < 2**31:
                key.fail("Use increasing, nonnegative local frames.")
            last = k["frame"]
            for name in ("x", "y"):
                if type(k[name]) not in (int, float) or not 0 <= k[name] <= 1:
                    key.fail("Focus must be inside the source.")
            if k.get("easing", "linear") not in ("linear", "hold", "ease_in_out") or (
                "zoom" in k and not 1 <= key["zoom"].positive() <= 32
            ):
                key.fail("Use linear, hold or ease_in_out and zoom between one and 32.")
    if "background" in d:
        import re

        if not re.fullmatch("[0-9a-fA-F]{6}", row["background"].text()):
            row.fail("Use six RGB hex digits.")


def geometry(source, canvas, options):
    ref = Field(options, "Variant framing")
    validate(ref)
    p = source.media.properties
    w, h = p["width"], p["height"]
    try:
        ratio = Fraction(p.get("sar", "1:1").replace(":", "/"))
        if ratio <= 0 or p.get("rotation", 0) % 90:
            raise ValueError
        w = max(1, round(w * ratio))
    except (ValueError, TypeError, ZeroDivisionError, AttributeError) as exc:
        raise ProjectError("Unsupported source orientation or pixel aspect.") from exc
    if p.get("rotation", 0) % 180:
        w, h = h, w
    aspect = canvas["width"] / canvas["height"] * h / w
    fit = options.get("fit", "cover")
    if fit == "contain" and ("background" not in options or set(options) & {"focus", "rect"}):
        ref.fail("Contain needs an explicit background and no crop.")
    data = dict(size=[w, h], canvas=canvas, fit=fit, background=options.get("background"), keys=[])
    if "rect" in options:
        x, y, a, b = options["rect"]
        if options.get("units") == "pixels":
            x, y, a, b = x / w, y / h, a / w, b / h
        if x + a > 1 + 1e-10 or y + b > 1 + 1e-10 or min(a * w, b * h) < 1 - 1e-8:
            ref.fail("Rectangle outside oriented full source.")
        # Inscribe the target aspect without stretching even for rounded pixel coordinates.
        cx, cy = x + a / 2, y + b / 2
        a, b = min(a, b * aspect), min(b, a / aspect)
        data["keys"].append(dict(frame=0, box=[cx - a / 2, cy - b / 2, a, b]))
    elif fit == "contain":
        data["keys"].append(dict(frame=0, box=[0, 0, 1, 1]))
    else:
        for point in options.get("focus", [dict(frame=0, x=0.5, y=0.5)]):
            z = point.get("zoom", 1)
            a, b = min(1.0, aspect) / z, min(1.0, 1 / aspect) / z
            x = min(1 - a, max(0, point["x"] - a / 2))
            y = min(1 - b, max(0, point["y"] - b / 2))
            data["keys"].append(
                dict(frame=point["frame"], box=[x, y, a, b], easing=point.get("easing", "linear"))
            )
    return data


def at(data, frame):
    keys = data["keys"]
    prev = keys[0]
    for point in keys[1:]:
        if frame < point["frame"]:
            t = max(0, (frame - prev["frame"]) / (point["frame"] - prev["frame"]))
            if point["easing"] == "hold":
                t = 0
            elif point["easing"] == "ease_in_out":
                t = t * t * (3 - 2 * t)
            return [a + (b - a) * t for a, b in zip(prev["box"], point["box"], strict=True)]
        prev = point
    return prev["box"]
