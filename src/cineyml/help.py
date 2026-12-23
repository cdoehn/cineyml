"""Lesbare Hilfe direkt aus dem vollständigen argparse-Befehlsbaum."""

import os
import re
from argparse import _SubParsersAction
from itertools import groupby
from textwrap import wrap

ARGS = {
    "ABGABE": "Projektinterner Ausgabeordner mit delivery.json.",
    "SPRACHE": "Sprachkennung aus finish.subtitles, etwa de oder en.",
    "ORDNER": "Projektordner mit cineyml.yml.",
    "DATEI": "Lokale Quelldatei. Ein Import übernimmt sie in den Medienordner.",
    "ASSET-ID": "ID des Assets aus dem Medienverzeichnis.",
    "KANDIDATEN-ID": "ID einer registrierten Variante dieses Assets.",
    "FASSUNG": "main oder eine ID aus cuts in cineyml.yml.",
    "FIGUREN-ID": "ID einer Figur in screenplay.yml.",
    "SZENEN-ID": "ID einer Szene in screenplay.yml.",
    "JOB-ID": "ID des Produktionsauftrags.",
    "PROMPT-ID": "ID einer Promptdefinition.",
    "LAUF-ID": "ID des gespeicherten Produktionslaufs.",
    "ALIAS": "Lokaler Alias des Kling-Elements.",
}
EXAMPLES = {
    "deliver create": "kino --fps 24 --subtitles de --subtitles en --bake",
    "deliver check": "output/delivery-kino-beispiel --json",
    "subtitles export": "de --cut main",
    "": "doctor --json",
    "asset import": "station-wide ../vorplatz.png",
    "asset show": "station-wide --json",
    "asset select": "station-wide cand-beispiel",
    "asset approve": "station-wide",
    "audio analyze": "assets/media/speech",
    "audio export": "--cut main",
    "cut approve": "kino",
    "cut status": "kino --json",
    "element create": "mara --dry-run",
    "element delete": "mara --confirm studio:42 --dry-run",
    "element show": "mara",
    "generate": "job-station-gong --dry-run",
    "init": "mein-film",
    "job show": "job-station-gong",
    "prompt show": "nacht",
    "render": "--animatic --scene bahnhof --passage 2 --scale 0.5",
    "run resume": "run-beispiel",
    "run status": "run-beispiel --json",
    "screenplay show": "scene-001",
    "screenplay character": "mara",
    "storyboard": "--html",
    "validate": "--full",
    "doctor": "--json",
}
NOTES = {
    "": "Nutze --help nach einem Befehl oder Unterbefehl. Beginne mit doctor, danach mit init und validate. Projektpfade sind relativ zum Filmordner.",
    "deliver": "Zuerst eine Fassung mit cut approve sichern. Die Abgabe verwendet deren Originale. Zur erneuten Prüfung den ausgegebenen Projektpfad verwenden.",
    "subtitles": "Die Sprachkennungen stehen in finish.subtitles. render --subtitles brennt die gewählte Sprache ein. Für eine separate SRT-Datei genügt der erfasste Text mit Zeiten.",
    "audio": "Der Export berücksichtigt die Mischung der Fassung mit allen Pegeln und Effekten. Solo und Stumm gelten nur für das Abhören mit render --animatic.",
    "asset": "Eine Auswahl ändert den Filmschnitt erst nach der ausdrücklichen Freigabe mit asset approve.",
    "render": "Ohne Bereich gilt der Gesamtschnitt. Die Auswahl folgt der Schnittreihenfolge. Ausschnitte und Vorschauen erhalten eigene Dateien im Ausgabeordner. Die Endgrenze gehört nicht zum Ausschnitt.",
    "cut": "main verwendet files.timeline. Eine Abnahme bindet Schnitt und Medien und bleibt unter approvals als Text versionierbar.",
    "element": "create und delete verwenden das gewählte Konto. Prüfe Ziel und Kosten zuerst mit --dry-run.",
    "generate": "Jeder Aufruf ohne --dry-run startet einen neuen Lauf. Bei Unterbrechung zuerst run status prüfen.",
    "run": "Status und Kosten lesen lokale Daten. resume kann weitere kostenpflichtige Varianten bestellen.",
    "storyboard": "Zeigt die Schnittreihenfolge. Die HTML-Datei enthält die Vorschaubilder und lässt sich offline öffnen.",
    "screenplay": "Die Erzählreihenfolge kann von der Schnittfolge abweichen.",
}


def children(parser):
    return next((a.choices for a in parser._actions if isinstance(a, _SubParsersAction)), {})


def pages(parser):
    yield parser
    for sub in children(parser).values():
        yield from pages(sub)


# Die sechs Rollen entsprechen der Terminalhilfe von SpecRoad.
COLORS = {
    "heading": "1;38;2;255;204;136",
    "command": "1;38;2;244;183;206",
    "option": "1;38;2;195;203;255",
    "literal": "38;2;165;229;224",
    "rule": "38;2;168;132;155",
    "note": "38;2;208;177;194",
}
TOKEN = re.compile(r"(?<![\w-])(?:(?P<option>--[\w-]+|-h)|(?P<literal>cineyml))\b")


def _terminal(stream):
    try:
        if stream is None or not stream.isatty():
            return False, 76
    except AttributeError, OSError, ValueError:
        return False, 76
    try:
        columns = os.get_terminal_size(stream.fileno()).columns or 76
    except AttributeError, OSError, ValueError:
        columns = 76
    color = "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    return color, max(32, min(100, columns))


def page(parser, *, stream=None):
    """Erst Klartext umbrechen, dann die sichtbaren Teile einfärben."""
    color, width = _terminal(stream)
    lines = []

    def paint(role, text):
        return f"\033[{COLORS[role]}m{text}\033[0m" if color and text else text

    def syntax(text):
        return TOKEN.sub(lambda match: paint(match.lastgroup, match[0]), text) if color else text

    def paragraph(text, prefix="", continuation=""):
        for line in wrap(
            text,
            width - len(prefix),
            subsequent_indent=continuation,
            break_long_words=False,
            break_on_hyphens=False,
        ):
            lines.append(paint("rule", prefix) + syntax(line))

    def section(title):
        rule = "  " + "─" * min(42, width - len(title) - 2)
        lines.extend(["", paint("heading", title) + paint("rule", rule)])

    def entry(label, note, hint):
        head = syntax(label) if label.startswith("-") else paint("command", label)
        if len(label) + len(note) + 3 <= width:
            lines.append(head + paint("note", f" ({note})"))
        else:
            lines.append(head)
            lines.append(paint("note", f"  ({note})"))
        paragraph(hint, "  ")

    key = parser.prog.removeprefix("cineyml").strip()
    group = key.partition(" ")[0]
    lines.extend([paint("heading", "CineYML  /  Hilfe"), paint("rule", "─" * width)])
    paragraph(parser.description)
    section("Aufruf")
    project = group not in ("doctor", "init", "")
    prefix = "cineyml [--project ORDNER] " if project else "cineyml "
    paragraph(prefix + " ".join(filter(None, (key, parser.syntax))), continuation="    ")

    subs = children(parser)
    if subs:
        section("Befehle")
        letters = groupby(sorted(subs), lambda name: name[0].upper())
        for index, (letter, keys) in enumerate(letters):
            if index:
                lines.append("")
            lines.append(paint("heading", letter))
            names = list(keys)
            for i, name in enumerate(names):
                node = subs[name]
                last = i + 1 == len(names)
                lines.append(paint("rule", "└─ " if last else "├─ ") + paint("command", name))
                indent = "   " if last else "│  "
                paragraph(node.description, indent + "  ")
                branches = sorted(children(node).items())
                for j, (verb, sub) in enumerate(branches):
                    end = j + 1 == len(branches)
                    label = indent + ("└─ " if end else "├─ ")
                    lines.append(paint("rule", label) + paint("command", f"{name} {verb}"))
                    paragraph(sub.description, indent + ("     " if end else "│    "))

    positional = [
        a for a in parser._actions if not a.option_strings and not isinstance(a, _SubParsersAction)
    ]
    if positional:
        section("Argumente")
        for i, a in enumerate(positional):
            label = parser.syntax.split()[i].strip("[]")
            hint = ARGS[label]
            if key == "init":
                hint = "Neuer oder leerer Ordner für das Filmprojekt."
            if key == "audio analyze":
                hint = "Projektinterner Ordner mit WAV-Aufnahmen."
            entry(label, "Pflicht" if a.required else "optional", hint)
    section("Optionen")
    if project:
        entry(
            "--project ORDNER",
            "optional, vor dem Befehl",
            "Ohne Angabe das Projekt ab dem aktuellen Ordner suchen.",
        )
    for a in parser._actions:
        if not a.option_strings:
            continue
        label = ", ".join(a.option_strings)
        if a.metavar:
            label += " " + (" ".join(a.metavar) if isinstance(a.metavar, tuple) else a.metavar)
        entry(label, "Pflicht" if a.required else "optional", a.help)
    section("Exitcodes")
    for code, meaning in enumerate(
        ("Erfolgreich", "Projekt-, Medien- oder Ausführungsfehler", "Ungültiger Aufruf")
    ):
        first, *rest = wrap(meaning, width - 3)
        lines.append(paint("literal", f"{code}  ") + first)
        lines.extend("   " + line for line in rest)
    if group in NOTES:
        section("Hinweise")
        paragraph(NOTES[group])
    section("Beispiele")
    # Beispiele bleiben auch auf schmalen Terminals als eine Zeile kopierbar.
    if subs:
        lines.append(syntax(parser.prog + " " + sorted(subs)[0] + " --help"))
    if key in EXAMPLES or not subs:
        lines.append(syntax((parser.prog + " " + EXAMPLES.get(key, "--json")).strip()))
    return "\n".join(lines) + "\n"
