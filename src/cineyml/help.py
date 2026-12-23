"""Lesbare Hilfe direkt aus dem vollständigen argparse-Befehlsbaum."""

from argparse import _SubParsersAction
from itertools import groupby
from textwrap import fill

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


def page(parser):
    key = parser.prog.removeprefix("cineyml").strip()
    group = key.partition(" ")[0]
    lines = ["CineYML  /  Hilfe", "─" * 76, fill(parser.description, 76)]

    def section(title):
        lines.extend(["", title + "  " + "─" * 42])

    section("Aufruf")
    project = group not in ("doctor", "init", "")
    prefix = "cineyml [--project ORDNER] " if project else "cineyml "
    lines.append(
        fill(
            (prefix + " ".join(part for part in (key, parser.syntax) if part)).strip(),
            76,
            subsequent_indent="    ",
        )
    )
    subs = children(parser)
    if subs:
        section("Befehle")
        for letter, keys in groupby(sorted(subs), lambda name: name[0].upper()):
            lines.append(letter)
            names = list(keys)
            for i, name in enumerate(names):
                node = subs[name]
                last = i + 1 == len(names)
                lines.append(("└─ " if last else "├─ ") + name)
                indent = "   " if last else "│  "
                lines.append(
                    fill(node.description, 76, initial_indent=indent, subsequent_indent=indent)
                )
                branches = list(sorted(children(node).items()))
                for j, (verb, sub) in enumerate(branches):
                    label = indent + ("└─ " if j + 1 == len(branches) else "├─ ")
                    lines.append(
                        fill(
                            f"{name} {verb}  {sub.description}",
                            76,
                            initial_indent=label,
                            subsequent_indent=indent + "   ",
                        )
                    )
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
            lines.extend([f"{label} ({'Pflicht' if a.required else 'optional'})", "  " + hint])
    section("Optionen")
    if project:
        lines.extend(
            [
                "--project ORDNER (optional, vor dem Befehl)",
                "  Ohne Angabe das Projekt ab dem aktuellen Ordner suchen.",
            ]
        )
    for a in parser._actions:
        if not a.option_strings:
            continue
        label = ", ".join(a.option_strings)
        if a.metavar:
            label += " " + (" ".join(a.metavar) if isinstance(a.metavar, tuple) else a.metavar)
        lines.append(label + (" (Pflicht)" if a.required else " (optional)"))
        lines.append(fill(a.help, 76, initial_indent="  ", subsequent_indent="  "))
    section("Exitcodes")
    lines.extend(
        ["0  Erfolgreich", "1  Projekt-, Medien- oder Ausführungsfehler", "2  Ungültiger Aufruf"]
    )
    if group in NOTES:
        section("Hinweise")
        lines.append(fill(NOTES[group], 76))
    section("Beispiele")
    if subs:
        lines.append(parser.prog + " " + sorted(subs)[0] + " --help")
    if key in EXAMPLES or not subs:
        lines.append((parser.prog + " " + EXAMPLES.get(key, "--json")).strip())
    return "\n".join(lines) + "\n"
