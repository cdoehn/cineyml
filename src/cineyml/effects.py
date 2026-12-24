"""Typed effect descriptions shared by YAML, the editor and output."""

import math
from decimal import Decimal

from .media import fingerprint, probe
from .project.data import Field
from .tracks import EFFECTS

UNIT = (1, 0, 1)
HZ = (1000, 1, 96000)
DB = (0, -60, 60)
SHIFT = (0, -1, 1)
SIGMA = (3, 0.01, 100)
GRADE = dict(
    exposure=(0, -3, 3),
    temperature=(6500, 1000, 40000),
    tint=SHIFT,
    contrast=(1, 0, 3),
    pivot=(0.5, 0, 1),
    gamma=(1, 0.1, 10),
    saturation=(1, 0, 3),
    vibrance=SHIFT,
    hue=(0, -180, 180),
    black=(0, 0, 0.99),
    white=(1, 0.01, 1),
    lift=SHIFT,
    gain=(1, 0, 4),
)
PICTURE = {
    "gaussian_blur": dict(sigma_px=SIGMA, vertical_px=SIGMA),
    "bloom": dict(threshold=(0.8, 0, 1), soft_knee=(0.1, 0, 1), radius_px=SIGMA),
    "vignette": dict(x=(0.5, 0, 1), y=(0.5, 0, 1), strength=UNIT, radius=(0.7, 0.01, 2)),
    "denoise": dict(spatial=(3, 0, 20), temporal=(4, 0, 20)),
    "deband": dict(threshold=(0.02, 0.0001, 0.5), radius_px=(16, 1, 128)),
    "sharpen": dict(strength=(0.5, 0, 2), radius_px=(2, 1, 6), threshold=(0, 0, 1)),
    "grain": dict(strength=(2, 0, 100), seed=(42, 0, 2147483647)),
    "grade": GRADE,
    "curves": {},
    "lut": {},
    "color_balance": {
        k + r: SHIFT
        for k in ("red_", "green_", "blue_")
        for r in ("shadows", "midtones", "highlights")
    },
    "selective_color": dict(
        center=(0, -180, 180),
        width=(60, 1, 180),
        hue=(0, -180, 180),
        saturation=SHIFT,
        lightness=SHIFT,
    ),
}
AUDIO = {
    **EFFECTS,
    "highpass": dict(hz=HZ),
    "lowpass": dict(hz=HZ),
    "lowshelf": dict(hz=HZ, gain_db=DB),
    "highshelf": dict(hz=HZ, gain_db=DB),
    "gate": EFFECTS["compressor"],
    "expander": EFFECTS["compressor"],
    "gain": dict(gain_db=DB),
    "convolution": dict(pre_delay_ms=(0, 0, 1000)),
    "limiter": dict(ceiling_dbtp=(-1, -18, 0), lookahead_ms=(5, 0.1, 80), release_ms=(50, 1, 8000)),
    "stereo_width": dict(width=(1, 0, 2)),
}
SPECIAL = {
    "curves": ("master", "red", "green", "blue"),
    "lut": ("media", "input", "output"),
    "convolution": ("impulse",),
}


def numeric(ref, low, high):
    v = ref.value
    if type(v) not in (int, float, Decimal) or not math.isfinite(v) or not low <= v <= high:
        ref.fail(f"Use a number between {low} and {high}.")
    return float(v)


def resource(project, ref, kind):
    if not project.portable:
        ref.fail("This effect requires a migrated project.")
    path = project.media_path(ref)
    if project.metadata_only:
        rec = project.dictionary[ref.text()]
        if kind != "file" and rec["kind"] not in kind:
            ref.fail("Wrong effect input type.")
        return path
    if kind != "file" and probe(path).kind not in kind:
        ref.fail("Wrong effect input type.")
    project.bind(path, fingerprint(path)[1], ref.text())
    return path


def automation(ref, fps, low=0, high=1):
    if not isinstance(ref.value, dict):
        return numeric(ref, low, high)
    data = ref.fields(("points",), ("timebase", "interpolation"))
    if data.get("timebase", "shot") not in ("source", "shot", "film") or data.get(
        "interpolation", "linear"
    ) not in ("linear", "hold"):
        ref.fail("Expected source, shot or film time and linear or hold interpolation.")
    points = []
    for p in ref["points"].items():
        p.fields(("value",), ("frame", "time", "timecode"))
        if len(p.value) != 2:
            p.fail("Use exactly one frame, time or timecode.")
        from .timecode import frames

        n = (
            float(fps) * numeric(p["time"], 0, 1e9)
            if "time" in p.value
            else frames(p["frame" if "frame" in p.value else "timecode"], fps)
        )
        if n < 0 or points and n <= points[-1][0]:
            p.fail("Use increasing, non-negative keyframes.")
        points.append((n, numeric(p["value"], low, high)))
    if not points:
        ref.fail("No automation points.")
    return dict(
        timebase=data.get("timebase", "shot"),
        interpolation=data.get("interpolation", "linear"),
        points=points,
    )


def mask(project, ref):
    v = ref.fields(
        optional=(
            "shape",
            "media",
            "channel",
            "x",
            "y",
            "width",
            "height",
            "opacity",
            "feather_px",
            "invert",
        )
    )
    if (
        ("media" in v) == ("shape" in v)
        or v.get("shape", "rectangle") not in ("rectangle", "ellipse")
        or v.get("channel", "luma") not in ("luma", "alpha")
    ):
        ref.fail("Choose a media matte or a rectangle or ellipse.")
    result = {k: v[k] for k in ("shape", "channel", "media") if k in v}
    if "media" in v:
        result["path"] = resource(project, ref["media"], ("image", "video"))
    if "invert" in v:
        result["invert"] = ref["invert"].boolean()
    for k in ("x", "y", "width", "height", "opacity", "feather_px"):
        if k in v:
            result[k] = numeric(
                ref[k],
                0 if k not in ("width", "height") else 1,
                1 if k == "opacity" else 100 if k == "feather_px" else 32768,
            )
    return result


def stack(project, rows, audio=False):
    types = AUDIO if audio else PICTURE
    found = set()
    result = []
    presets = project.manifest.value.get("mastering", {}).get("presets", {})
    for i, src in enumerate(rows.items()):
        data = src.value
        if not isinstance(data, dict):
            src.fail("Expected an effect mapping.")
        chain = set()
        while "preset" in data:
            key = data["preset"]
            if not isinstance(key, str) or key in chain or key not in presets:
                src.fail("Unknown or cyclic effect preset.")
            chain.add(key)
            data = {**presets[key], **{k: v for k, v in data.items() if k != "preset"}}
        fx = Field(data, src.file, src.key)
        if "type" not in data:
            fx.fail("Missing effect type.")
        kind = fx["type"].text()
        if kind not in types:
            fx.fail("Unknown effect for this scope.")
        fx.fields(
            ("type",),
            (
                "id",
                "enabled",
                "mix",
                *(() if audio else ("mask",)),
                *types[kind],
                *SPECIAL.get(kind, ()),
            ),
        )
        eid = fx["id"].text() if "id" in data else f"{kind}-{i + 1}"
        if eid in found:
            fx.fail("Duplicate effect ID.")
        found.add(eid)
        row = dict(
            id=eid, type=kind, enabled=fx["enabled"].boolean() if "enabled" in data else True
        )
        if "mix" in data:
            row["mix"] = automation(fx["mix"], project.fps)
        if "mask" in data:
            row["mask"] = mask(project, fx["mask"])
        for k, (default, lo, hi) in types[kind].items():
            row[k] = numeric(fx[k], lo, hi) if k in data else default
        if row.get("hz", 0) >= project.manifest.value["render"]["audio_fps"] / 2:
            fx.fail("Filter frequency exceeds Nyquist.")
        if kind == "gaussian_blur" and "vertical_px" not in data:
            row["vertical_px"] = row["sigma_px"]
        if kind == "grade" and row["black"] >= row["white"]:
            fx.fail("Black must be below white.")
        if kind == "curves":
            for k in SPECIAL[kind]:
                if k not in data:
                    continue
                curve = []
                for pt in fx[k].items():
                    if len(pt.items()) != 2:
                        pt.fail("Expected [input, output].")
                    x, y = [numeric(t, 0, 1) for t in pt.items()]
                    if curve and x <= curve[-1][0]:
                        pt.fail("Curve coordinates must increase.")
                    curve.append([x, y])
                if len(curve) < 2:
                    fx.fail("Specify two or more curve points.")
                row[k] = curve
            if not set(data) & set(SPECIAL[kind]):
                fx.fail("Specify a channel curve.")
        if kind == "convolution":
            if "impulse" not in data:
                fx.fail("Missing impulse response.")
            fx["impulse"].fields(("media",))
            row["impulse"] = fx["impulse"]["media"].text()
            row["path"] = resource(project, fx["impulse"]["media"], ("audio",))
        if kind == "lut":
            from .finishing import cube

            if "media" not in data or any(
                data.get(k, "bt709") != "bt709" for k in ("input", "output")
            ):
                fx.fail("Use a BT.709 CUBE media ID.")
            row["media"] = fx["media"].text()
            row["cube"] = cube(project, fx["media"])
        result.append(row)
    return result


def public(data):
    if isinstance(data, dict):
        return {k: public(v) for k, v in data.items() if k not in ("path", "cube")}
    if isinstance(data, (list, tuple)):
        return [public(v) for v in data]
    return data
