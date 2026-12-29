"""Farbprofile, Looks, Masken und zeitcodierte Texte einer Fassung."""

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction

from .cut import boundary
from .media import fingerprint
from .project.data import ProjectError
from .tracks import instant, integer, param, source

PROFILES = ("bt709", "smpte170m")
ORDER = [
    "source",
    "correction",
    "motion",
    "mask",
    "composite",
    "sequence",
    "transition",
    "look",
    "grain",
    "titles",
    "subtitles",
    "output",
]


@dataclass
class Finish:
    output: str = "bt709"
    shots: dict = field(default_factory=dict)
    sequences: dict = field(default_factory=dict)
    look: dict = field(default_factory=dict)
    grain: tuple | None = None
    titles: list = field(default_factory=list)
    subtitles: dict = field(default_factory=dict)
    effects: dict = field(default_factory=dict)
    global_effects: list = field(default_factory=list)
    active: bool = False

    def report(self):
        def summary(look):
            return {k: v for k, v in look.items() if k != "cube"}

        from .effects import public

        return dict(
            effects=public(self.effects),
            global_effects=public(self.global_effects),
            order=ORDER,
            working="bt709",
            output=self.output,
            shots=self.shots,
            sequences={k: summary(v) for k, v in self.sequences.items()},
            look=summary(self.look),
            grain=self.grain,
            languages=list(self.subtitles),
        )


def profile(project, ref):
    if isinstance(ref.value, dict):
        ref.fields(("file",))
        ref = project.document(ref["file"])
        ref.fields(("profile",))
        ref = ref["profile"]
    if ref.text() not in PROFILES:
        ref.fail("Color profile must be bt709 or smpte170m.")
    return ref.text()


def binary(project, ref, description):
    path = project.media_path(ref)
    if project.metadata_only:
        project.bind(path, path.stem, ref.text())
        return b""
    if not path.is_file():
        ref.fail(f"{description} “{ref.value}” is missing.")
    project.bind(path, fingerprint(path)[1], ref.text())
    return path.read_bytes()


def color(row):
    limits = {
        "exposure": (0, -3, 3),
        "temperature": (6500, 1000, 40000),
        "contrast": (1, 0, 2),
        "saturation": (1, 0, 3),
    }
    row.fields(optional=tuple(limits))
    return {k: param(row, k, *limits[k]) for k in row.value}


def correction(project, row):
    result = color(row["color"]) if "color" in row.value else {}
    result["profile"] = profile(project, row["profile"]) if "profile" in row.value else "bt709"
    return result


def cube(project, ref):
    data = binary(project, ref, "LUT")
    if project.metadata_only:
        return b""
    try:
        rows = []
        size = None
        for line in data.decode("utf8").splitlines():
            parts = line.partition("#")[0].split()
            if not parts or parts[0] == "TITLE":
                continue
            if parts[0] == "LUT_3D_SIZE" and len(parts) == 2 and size is None:
                size = int(parts[1])
                continue
            if parts[0] in ("DOMAIN_MIN", "DOMAIN_MAX"):
                if len(parts) != 4 or not all(
                    float(k) == int(parts[0] == "DOMAIN_MAX") for k in parts[1:]
                ):
                    raise ValueError
                continue
            if len(parts) != 3 or not all(math.isfinite(float(k)) for k in parts):
                raise ValueError
            rows.append(" ".join(parts))
        if not size or not 2 <= size <= 65 or size**3 != len(rows):
            raise ValueError
    except ValueError, UnicodeError:
        ref.fail(f"Invalid 3D LUT “{ref.value}”.")
    return (f"LUT_3D_SIZE {size}\n" + "\n".join(rows) + "\n").encode()


def look(project, ref):
    ref.fields(optional=("color", "lut"))
    result = color(ref["color"]) if "color" in ref.value else {}
    if "lut" in ref.value:
        lut = ref["lut"]
        lut.fields(("file", "input", "output"), ("intensity",))
        for key in ("input", "output"):
            if profile(project, lut[key]) != "bt709":
                lut[key].fail("LUT does not match the BT.709 working space.")
        result.update(
            cube=cube(project, lut["file"]),
            sha256=project.bindings[
                lut["file"].text()
                if project.portable
                else project.source_key(project.media_path(lut["file"]))
            ],
            file=lut["file"].text(),
            intensity=param(lut, "intensity", 1, 0, 1),
        )
    return result


def mask(project, row, cut, off, a, b):
    if "mask" not in row.value:
        return None
    ref = row["mask"]
    ref.fields(optional=("file", "asset", "start", "invert", "softness"))
    src = source(project, ref, True)
    if not src.path:
        ref.fail("Missing approved mask source.")
    start = instant(ref, "start", cut) + max(0, off - instant(row, "start", cut))
    if start < 0 or (
        src.kind == "video"
        and (
            not src.media
            or not src.media.duration
            or Fraction(str(src.media.duration)) < start + (b - a) / cut.fps
        )
    ):
        ref.fail("Mask range outside the source.")
    inverse = ref["invert"].boolean() if "invert" in ref.value else False
    return src, start, inverse, param(ref, "softness", 0, 0, 100)


def caption(project, row, cut, subtitle=False):
    row.fields(
        ("text", "at", "duration"),
        ("id", "font", "size", "color", "x", "y", "fade_in", "fade_out", "roll"),
    )
    a = instant(row, "at", cut)
    length = instant(row, "duration", cut)
    b = a + length
    first, stop = boundary(a, cut.fps), boundary(b, cut.fps)
    if a < 0 or b > cut.duration or first >= stop:
        row.fail("Invalid text interval.")
    fades = [instant(row, key, cut) for key in ("fade_in", "fade_out")]
    if min(fades) < 0 or sum(fades) > length:
        row.fail("Invalid text fade.")
    text = row["text"].text()
    if "\x00" in text or "\r" in text or "\n\n" in text:
        row.fail("Invalid text or blank line.")
    font = None
    if "font" in row.value:
        font = binary(project, row["font"], "Font")
        if not project.metadata_only and font[:4] not in (b"OTTO", b"\x00\x01\x00\x00"):
            row["font"].fail("Expected a TTF or OTF font.")
    elif not subtitle:
        row.fail("Set font to a project font.")
    size = integer(row, "size", 32)
    rgb = row["color"].text() if "color" in row.value else "ffffff"
    if not re.fullmatch("[0-9A-Fa-f]{6}", rgb) or not 1 <= size <= 4096:
        row.fail("Invalid font size or six-digit RGB color.")
    return dict(
        text=text,
        first=first,
        stop=stop,
        font=font,
        size=size,
        color=rgb,
        x=integer(row, "x", "(w-text_w)/2"),
        y=integer(row, "y", "h-text_h-h/12" if subtitle else "(h-text_h)/2"),
        roll=row["roll"].boolean() if "roll" in row.value else False,
        fade_in=boundary(fades[0], cut.fps),
        fade_out=boundary(fades[1], cut.fps),
    )


def finishing(project, cut):
    from .effects import stack

    result = Finish()
    root = project.finish
    if root and "effects" in root.value:
        result.global_effects = stack(project, root["effects"])
    if root:
        for name, ids in (
            ("scene_effects", {i.clip.shot.scene for i in cut.placements}),
            ("sequence_effects", {i.clip.direction.sequence for i in cut.placements}),
        ):
            if name in root.value:
                root[name].fields(optional=tuple(ids))
    for item in cut.placements:
        row = item.clip.shot.source
        stages = stack(project, row["effects"]) if "effects" in row.value else []
        if root:
            for scope, k in (
                ("scene_effects", item.clip.shot.scene),
                ("sequence_effects", item.clip.direction.sequence),
            ):
                if k in root.value.get(scope, {}):
                    stages.extend(stack(project, root[scope][k]))
        if stages:
            result.active = True
            result.effects[item.clip.shot.id] = stages
        result.shots[item.clip.shot.id] = correction(project, row)
        result.active |= "color" in row.value or "profile" in row.value
    root = project.finish
    if not root:
        return result
    result.active = True
    root.fields(
        optional=(
            "output",
            "sequences",
            "look",
            "grain",
            "titles",
            "subtitles",
            "effects",
            "scene_effects",
            "sequence_effects",
        )
    )
    if "output" in root.value:
        result.output = profile(project, root["output"])
    if "sequences" in root.value:
        seq = root["sequences"]
        seq.fields(optional=tuple(c.clip.direction.sequence for c in cut.placements))
        for key in seq.value:
            result.sequences[key] = look(project, seq[key])
    if "look" in root.value:
        result.look = look(project, root["look"])
    if "grain" in root.value:
        grain = root["grain"]
        grain.fields(("strength", "seed"))
        strength, seed = integer(grain, "strength"), integer(grain, "seed")
        if not 0 <= strength <= 100 or not 0 <= seed <= 2147483647:
            grain.fail("Invalid grain or seed.")
        result.grain = (strength, seed)
    if "titles" in root.value:
        result.titles = [caption(project, t, cut) for t in root["titles"].items()]
    if "subtitles" in root.value:
        subs = root["subtitles"]
        if not isinstance(subs.value, dict):
            subs.fail("Expected language codes with lists of captions.")
        for language in subs.value:
            if not re.fullmatch(r"[a-z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", language):
                subs.fail("Invalid language code.")
            entries = [caption(project, t, cut, True) for t in subs[language].items()]
            if not entries:
                subs[language].fail("No subtitles available.")
            result.subtitles[language] = entries
    return result


def language_entries(cut, lang):
    if lang not in cut.finish.subtitles:
        raise ProjectError(f"Unknown subtitle language “{lang}”.")
    return cut.finish.subtitles[lang]
