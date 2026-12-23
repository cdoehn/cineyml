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
    active: bool = False

    def report(self):
        def summary(look):
            return {k: v for k, v in look.items() if k != "cube"}

        return dict(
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
        ref.fail("Farbprofil muss bt709 oder smpte170m sein.")
    return ref.text()


def binary(project, ref, description):
    path = project.media_path(ref)
    if not path.is_file():
        ref.fail(f"{description} „{ref.value}“ fehlt.")
    project.bind(path, fingerprint(path)[1])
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
        ref.fail(f"Ungültige 3D-LUT „{ref.value}“.")
    return (f"LUT_3D_SIZE {size}\n" + "\n".join(rows) + "\n").encode()


def look(project, ref):
    ref.fields(optional=("color", "lut"))
    result = color(ref["color"]) if "color" in ref.value else {}
    if "lut" in ref.value:
        lut = ref["lut"]
        lut.fields(("file", "input", "output"), ("intensity",))
        for key in ("input", "output"):
            if profile(project, lut[key]) != "bt709":
                lut[key].fail("LUT passt nicht zum Arbeitsfarbraum bt709.")
        result.update(
            cube=cube(project, lut["file"]),
            sha256=project.bindings[
                project.media_path(lut["file"]).relative_to(project.root).as_posix()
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
        ref.fail("Für die Maske fehlt die freigegebene Quelle.")
    start = instant(ref, "start", cut) + max(0, off - instant(row, "start", cut))
    if start < 0 or (
        src.kind == "video"
        and (
            not src.media
            or not src.media.duration
            or Fraction(str(src.media.duration)) < start + (b - a) / cut.fps
        )
    ):
        ref.fail("Maskenbereich außerhalb der Quelle.")
    inverse = ref["invert"].boolean() if "invert" in ref.value else False
    return src, start, inverse, param(ref, "softness", 0, 0, 100)


def caption(project, row, cut, subtitle=False):
    row.fields(
        ("text", "at", "duration"),
        ("font", "size", "color", "x", "y", "fade_in", "fade_out", "roll"),
    )
    a = instant(row, "at", cut)
    length = instant(row, "duration", cut)
    b = a + length
    first, stop = boundary(a, cut.fps), boundary(b, cut.fps)
    if a < 0 or b > cut.duration or first >= stop:
        row.fail("Ungültiges Textintervall.")
    fades = [instant(row, key, cut) for key in ("fade_in", "fade_out")]
    if min(fades) < 0 or sum(fades) > length:
        row.fail("Ungültige Textblende.")
    text = row["text"].text()
    if "\x00" in text or "\r" in text or "\n\n" in text:
        row.fail("Ungültiger Text oder Leerzeile.")
    font = None
    if "font" in row.value:
        font = binary(project, row["font"], "Schrift")
        if font[:4] not in (b"OTTO", b"\x00\x01\x00\x00"):
            row["font"].fail("TTF- oder OTF-Schrift erwartet.")
    elif not subtitle:
        row.fail("Eine Projekt-Schrift als font angeben.")
    size = integer(row, "size", 32)
    rgb = row["color"].text() if "color" in row.value else "ffffff"
    if not re.fullmatch("[0-9A-Fa-f]{6}", rgb) or not 1 <= size <= 4096:
        row.fail("Schriftgröße oder sechsstellige RGB-Farbe ungültig.")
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
    result = Finish()
    for item in cut.placements:
        row = item.clip.shot.source
        result.shots[item.clip.shot.id] = correction(project, row)
        result.active |= "color" in row.value or "profile" in row.value
    root = project.finish
    if not root:
        return result
    result.active = True
    root.fields(optional=("output", "sequences", "look", "grain", "titles", "subtitles"))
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
            grain.fail("Ungültige Körnung oder Startwert.")
        result.grain = (strength, seed)
    if "titles" in root.value:
        result.titles = [caption(project, t, cut) for t in root["titles"].items()]
    if "subtitles" in root.value:
        subs = root["subtitles"]
        if not isinstance(subs.value, dict):
            subs.fail("Sprachkennungen mit Textlisten erwartet.")
        for language in subs.value:
            if not re.fullmatch(r"[a-z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", language):
                subs.fail("Ungültige Sprachkennung.")
            entries = [caption(project, t, cut, True) for t in subs[language].items()]
            if not entries:
                subs[language].fail("Keine Untertitel vorhanden.")
            result.subtitles[language] = entries
    return result


def language_entries(cut, lang):
    if lang not in cut.finish.subtitles:
        raise ProjectError(f"Unbekannte Untertitelsprache „{lang}“.")
    return cut.finish.subtitles[lang]
