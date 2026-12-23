"""Konsolenbefehl für CineYML."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

from . import editions
from .assets import Catalog
from .cut import arrange
from .diagnostics import environment_report
from .generation.adapters import protected
from .generation.cli import production_commands
from .generation.ledger import Ledger, locked
from .generation.model import Production
from .output import board as board_data
from .output.analysis import analyze
from .output.render import render
from .project.create import create
from .project.data import ProjectError
from .project.loader import open_project
from .runtime import inspect_environment
from .screenplay import describe_character, describe_scene, read_screenplay, scene_title
from .sound import mix
from .sources import resolve_clips
from .timeline import load_shots


class Parser(argparse.ArgumentParser):
    def __init__(self, *, syntax: str, **kwargs):
        super().__init__(
            usage=argparse.SUPPRESS,
            add_help=False,
            allow_abbrev=False,
            **kwargs,
        )
        self.syntax = syntax
        self.formatter_class = argparse.RawDescriptionHelpFormatter
        self.options = self.add_argument_group("Optionen")
        self.options.add_argument("-h", "--help", action="help", help="Diese Hilfe anzeigen.")

    def format_help(self):
        from .help import page

        return page(self)

    def print_help(self, file=None):
        from .help import page

        stream = sys.stdout if file is None else file
        stream.write(page(self, stream=stream))

    def error(self, message):
        # argparse enthält in Fehlertexten möglicherweise vertrauliche Eingaben.
        self.exit(
            2,
            f"Fehler – Befehl oder Argument fehlt oder ist ungültig. Siehe {self.prog} --help.\n",
        )


def doctor(args: argparse.Namespace) -> int:
    environment = inspect_environment()
    print(environment_report(environment, as_json=args.json))
    return 0 if environment.ok else 1


def initialize(args):
    root = create(args.directory)
    print(f"Filmprojekt „{root.name}“ angelegt. Prüfe es mit cineyml validate.")
    return 0


def _count(number: int, singular: str, plural: str) -> str:
    return f"{number} {singular if number == 1 else plural}"


def validate(args):
    project = open_project(args.project, args.cut)
    shots, notes, scenes = resolve_clips(project, "validate", full=args.full)
    cut = arrange(project, shots, notes)
    mix(cut)
    if project.review:
        editions.review(project, cut)
    Production(project).validate()
    if (
        "generation" in project.manifest.value["files"]
        or "runs_dir" in project.manifest.value["files"]
    ):
        Ledger(project).all()
    for note in notes:
        print(note)
    project.check_git()
    if not shots:
        print(
            "Hinweis – Die Timeline ist leer. Ergänze vor dem Rendern mindestens eine Einstellung."
        )
    title = project.manifest.value["project"]["title"]
    scene_count = _count(scenes, "Szene", "Szenen")
    shot_count = _count(len(shots), "Einstellung", "Einstellungen")
    print(f"Geprüft – {title} · {scene_count} · {shot_count}")
    return 0


def audio_report(args):
    for line in analyze(open_project(args.project), args.folder):
        print(line)
    return 0


def export_film(args):
    target, cut, notes = render(
        args.project,
        animatic=args.animatic,
        cut_id=args.cut,
        approval=args.approved,
        solo=args.solo,
        mute=args.mute,
        subtitles=args.subtitles,
        cache=args.cache,
        jobs=args.jobs,
        chunk_frames=args.chunk_frames,
        verify_cache=args.verify_cache,
        shot=args.shot,
        scene=args.scene,
        sequence=args.sequence,
        interval=args.interval,
        passage=args.passage,
        scale=args.scale,
    )
    for note in notes:
        print(f"Warnung – {note}", file=sys.stderr)
    frames = _count(cut.frames, "Bild", "Bilder")
    print(f"Film erstellt · {target} · {frames} · {float(cut.duration):g} s")
    return 0


def storyboard(args):
    project = open_project(args.project, args.cut)
    clips, notes, _ = resolve_clips(project, "storyboard")
    if all(c.duration is not None for c in clips):
        cut = arrange(project, clips, notes)
        for note in notes:
            print(note, file=sys.stderr)
    rows = board_data.rows(clips, args.shot)
    if all(c.duration is not None for c in clips):
        indexes = {p["id"]: p for p in editions.positions(cut)}
        for row in rows:
            row.update(indexes[row["id"]])
    if args.html:
        print(f"Storyboard erstellt · {board_data.write_board(project, clips, rows)}")
        return 0
    if args.json:
        print(json.dumps({"shots": rows}, ensure_ascii=False))
        return 0
    for row in rows:
        print(
            f"{row['scene']} · {row['id']} · {board_data.length(row)} · {board_data.caption(row)}"
        )
        for line in board_data.details(row):
            print("  " + line)
    if not rows:
        print("Die Timeline ist leer.")
    return 0


def manage_assets(args):
    project = open_project(args.project)
    if args.action in ("import", "select", "approve"):
        with locked(project):
            return _manage_assets(project, args)
    return _manage_assets(project, args)


def _manage_assets(project, args):
    catalog = Catalog(project)
    if args.action == "import":
        catalog.get_asset(args.id)
        load_shots(project, read_screenplay(project), catalog)
        candidate = catalog.add(args.id, Path(args.file))
        print(f"Importiert · {args.id} · {candidate}")
    elif args.action in {"select", "approve"}:
        candidate = catalog.decide(args.id, getattr(args, "candidate", None))
        print(
            f"{'Ausgewählt' if args.action == 'select' else 'Freigegeben'} · {args.id} · {candidate}"
        )
    else:
        rows = (
            [catalog.get_asset(args.id)] if args.action == "show" else list(catalog.assets.values())
        )
        if args.json:
            print(json.dumps({"assets": [row.value for row in rows]}, ensure_ascii=False))
            return 0
        if not rows:
            print("Noch keine Assets deklariert.")
        for row in rows:
            data = row.value
            print(f"{data['id']} · {data['kind']} · {data['description']}")
            print(f"  Kandidaten · {len(data['candidates'])}")
            if args.action == "show":
                for item in data["candidates"]:
                    print(
                        f"    {item['id']} · {item['path']} · {item['mime_type']} · {item['size_bytes']} Bytes"
                    )
            for key, caption, when in (
                ("selection", "Auswahl", "selected_at"),
                ("approval", "Freigabe", "approved_at"),
            ):
                decision = data.get(key)
                value = (
                    f"{decision['candidate']} · {decision['actor']} · {decision[when]}"
                    if decision
                    else "offen"
                )
                print(f"  {caption} · {value}")
    return 0


def asset_commands(commands):
    group = commands.add_parser(
        "asset",
        prog="cineyml asset",
        syntax="BEFEHL",
        description="Medien und Entscheidungen im Filmprojekt verwalten.",
        help="Medien importieren, auswählen und freigeben.",
    )
    group.set_defaults(handler=manage_assets)
    actions = group.add_subparsers(title="Befehle", metavar="BEFEHL", dest="action", required=True)
    for action, syntax, description in (
        ("list", "[--json]", "Alle Assets und ihren Bearbeitungsstand anzeigen."),
        ("show", "ASSET-ID [--json]", "Varianten, Auswahl und Freigabe anzeigen."),
        ("import", "ASSET-ID DATEI", "Eine lokale Datei als neuen Kandidaten registrieren."),
        (
            "select",
            "ASSET-ID KANDIDATEN-ID",
            "Eine Variante auswählen. Die Freigabe bleibt erhalten.",
        ),
        ("approve", "ASSET-ID", "Die ausgewählte Datei prüfen und freigeben."),
    ):
        command = actions.add_parser(
            action,
            prog=f"cineyml asset {action}",
            syntax=syntax,
            description=description,
            help=description,
        )
        if action != "list":
            command.add_argument("id", help=argparse.SUPPRESS)
        if action in ("list", "show"):
            command.options.add_argument(
                "--json", action="store_true", help="Assetdaten als JSON ausgeben."
            )
        elif action in ("import", "select"):
            command.add_argument(
                "file" if action == "import" else "candidate", help=argparse.SUPPRESS
            )


def screenplay(args):
    script = read_screenplay(open_project(args.project))
    if args.action == "show":
        print(describe_scene(script, args.id))
    elif args.action == "character":
        print(describe_character(script, args.id))
    else:
        rows = [
            {"id": key, "number": scene.value.get("number", i), "title": scene_title(scene)}
            for i, (key, scene) in enumerate(script.scenes.items(), 1)
        ]
        if args.json:
            print(json.dumps({"scenes": rows}, ensure_ascii=False))
        else:
            for scene in rows:
                print(f"{scene['number']} · {scene['id']} · {scene['title']}")
            if not rows:
                print("Noch keine Szenen im Drehbuch.")
    return 0


def build_parser():
    parser = Parser(
        prog="cineyml",
        color=False,
        syntax="[--project ORDNER] BEFEHL",
        description="CineYML – Werkzeuge für lokale Filmprojekte.",
    )
    parser.options.add_argument(
        "--version",
        action="version",
        version=f"cineyml {version('cineyml')}",
        help="Installierte CineYML-Version anzeigen.",
    )
    parser.options.add_argument(
        "--project",
        dest="locations",
        action="append",
        default=[],
        metavar="ORDNER",
        help="Filmprojekt wählen. Ohne Angabe beginnt die Suche im aktuellen Ordner.",
    )
    commands = parser.add_subparsers(
        title="Befehle", metavar="BEFEHL", required=True, dest="command"
    )
    asset_commands(commands)
    delivery_commands(commands)
    production_commands(commands)
    editions_group = commands.add_parser(
        "cut",
        prog="cineyml cut",
        syntax="BEFEHL",
        help="Schnittfassungen und Abnahmen verwalten.",
        description="Schnittfassungen und Abnahmen verwalten.",
    )
    operations = editions_group.add_subparsers(
        title="Befehle", metavar="BEFEHL", dest="action", required=True
    )
    for action, syntax, description in (
        ("list", "[--json]", "Alle Fassungen und Abnahmen auflisten."),
        ("status", "FASSUNG [--json]", "Produktionsstand, Bildgrenzen und Rückmeldungen anzeigen."),
        (
            "approve",
            "FASSUNG",
            "Schnitt und Medienbindungen einmalig unter approvals sichern. Für Änderungen eine neue ID verwenden.",
        ),
    ):
        command = operations.add_parser(
            action,
            prog="cineyml cut " + action,
            syntax=syntax,
            description=description,
            help=description,
        )
        command.set_defaults(handler=editions.execute)
        if action != "list":
            command.add_argument("id", help=argparse.SUPPRESS)
        if action != "approve":
            command.options.add_argument(
                "--json", action="store_true", help="Strukturierte Daten ausgeben."
            )
    sound = commands.add_parser(
        "audio",
        prog="cineyml audio",
        syntax="BEFEHL",
        description="Tonaufnahmen prüfen oder synchrone Mischungen und Einzelspuren ausgeben.",
        help="Ton prüfen und exportieren.",
    )
    actions = sound.add_subparsers(title="Befehle", metavar="BEFEHL", dest="action", required=True)
    analysis = actions.add_parser(
        "analyze",
        prog="cineyml audio analyze",
        syntax="ORDNER",
        description="Zeigt Dauer, integrierte Lautheit in LUFS und Sample-Spitze in dBFS je WAV-Datei. Der Ordner ist relativ zum Filmprojekt.",
        help="WAV-Dateien eines Projektordners prüfen.",
    )
    analysis.add_argument("folder", help=argparse.SUPPRESS)
    analysis.set_defaults(handler=audio_report)
    from .output.stems import export

    stems = actions.add_parser(
        "export",
        prog="cineyml audio export",
        syntax="[--cut FASSUNG | --approved FASSUNG]",
        description="Erzeugt einen neuen Ordner mit synchronen WAV-Dateien für Mischung, Ton ohne Dialog, Gruppen und Einzelspuren sowie einen Mischbericht.",
        help="Stereomischung, Gruppen und Einzelspuren als WAV ausgeben.",
    )
    source = stems.options.add_mutually_exclusive_group()
    source.add_argument("--approved", metavar="FASSUNG", help="Eine abgenommene Fassung verwenden.")
    stems.set_defaults(handler=export)
    movie = commands.add_parser(
        "render",
        prog="cineyml render",
        syntax="[--cut FASSUNG | --approved FASSUNG] [--animatic] [--shot ID | --scene ID | --sequence ID | --range VON BIS] [--passage N] [--scale FAKTOR] [--solo NAME] [--mute NAME] [--subtitles SPRACHE] [--cache] [--chunk-frames N] [--jobs N] [--verify-cache]",
        description="Erstellt eine MP4 mit H.264-Bild und AAC-Ton. Im Film gelten die Freigaben.",
        help="Lokale MP4-Datei erstellen.",
    )
    movie.options.add_argument(
        "--animatic",
        action="store_true",
        help="Eigene Vorschau mit gewählten Bildentwürfen und provisorischem Ton erstellen.",
    )
    area = movie.options.add_mutually_exclusive_group()
    movie.options.add_argument(
        "--cache",
        action="store_true",
        help="Abschnitte im Ausgabeordner speichern und gültige Teile beim Wiederholen oder Fortsetzen verwenden.",
    )
    movie.options.add_argument(
        "--chunk-frames",
        type=int,
        metavar="N",
        help="Abschnittslänge in Bildern. Aktiviert den Speicher, Standard 250.",
    )
    movie.options.add_argument(
        "--jobs",
        type=int,
        metavar="N",
        help="1 bis 32 Abschnitte parallel berechnen. Aktiviert den Speicher, Standard 1.",
    )
    movie.options.add_argument(
        "--verify-cache",
        action="store_true",
        help="Abschnitte verwenden und Pixel sowie Samples mit einer neuen seriellen Ausgabe vor der Kompression vergleichen. Benötigt zusätzlichen Platz.",
    )
    movie.options.add_argument(
        "--subtitles",
        metavar="SPRACHE",
        help="Eine Sprachfassung mit Projekt-Schrift ins Bild einbrennen. Ohne Angabe keine Untertitel.",
    )
    from .output import subtitles

    subs = commands.add_parser(
        "subtitles",
        prog="cineyml subtitles",
        syntax="BEFEHL",
        help="Untertitel ausgeben.",
        description="Sprachfassungen der gewählten Montage separat ausgeben.",
    )
    subcommand = subs.add_subparsers(
        title="Befehle", metavar="BEFEHL", dest="action", required=True
    )
    text = subcommand.add_parser(
        "export",
        prog="cineyml subtitles export",
        syntax="SPRACHE [--cut FASSUNG | --approved FASSUNG]",
        help="SRT-Datei einer Sprache erstellen.",
        description="Zeitcodierten UTF-8-Text einer Sprachfassung als neue SRT-Datei im Ausgabeordner speichern.",
    )
    text.add_argument("language", help=argparse.SUPPRESS)
    ref = text.options.add_mutually_exclusive_group()
    ref.add_argument("--cut", metavar="FASSUNG", help="Schnittfassung wählen. Standard ist main.")
    ref.add_argument("--approved", metavar="FASSUNG", help="Abgenommene Fassung verwenden.")
    text.set_defaults(handler=subtitles.export)
    area.add_argument(
        "--shot",
        metavar="ID",
        help="Eine Einstellung mit überlappenden Bildern und Tönen ausgeben.",
    )
    area.add_argument(
        "--scene", metavar="ID", help="Eine zusammenhängende Passage einer Szene ausgeben."
    )
    area.add_argument(
        "--sequence", metavar="ID", help="Eine zusammenhängende Passage einer Sequenz ausgeben."
    )
    area.add_argument(
        "--range",
        nargs=2,
        metavar=("VON", "BIS"),
        dest="interval",
        help="Sekunden, Frames wie 50f oder Zeitcode HH:MM:SS:FF im Gesamtschnitt, Ende exklusiv.",
    )
    movie.options.add_argument(
        "--passage",
        metavar="N",
        help="Vorkommen von Szene oder Sequenz ab 1, Pflicht bei mehreren.",
    )
    movie.options.add_argument(
        "--scale",
        metavar="FAKTOR",
        help="Eigene Vorschau, z. B. 0.5 für halbe Breite und Höhe. Maßstab über 0 bis 1, ganze Pixel.",
    )
    movie.set_defaults(handler=export_film)
    board = commands.add_parser(
        "storyboard",
        prog="cineyml storyboard",
        syntax="[--cut FASSUNG] [--shot ID] [--json | --html]",
        description="Zeigt Einstellungen in Schnittreihenfolge mit Bildstatus und Dauer.",
        help="Storyboard in Schnittreihenfolge lesen.",
    )
    board.options.add_argument(
        "--shot",
        metavar="ID",
        help="Nur diese Einstellung mit Regie und angrenzenden Zuständen zeigen.",
    )
    style = board.options.add_mutually_exclusive_group()
    style.add_argument(
        "--html",
        action="store_true",
        help="Bebildertes Storyboard als eigenständige HTML-Datei im Ausgabeordner speichern.",
    )
    style.add_argument("--json", action="store_true", help="Einstellungen als JSON ausgeben.")
    board.set_defaults(handler=storyboard)
    check = commands.add_parser(
        "doctor",
        prog="cineyml doctor",
        syntax="[--json]",
        description="Prüft Python, ffmpeg und ffprobe ohne Filmprojekt.",
        help="Verfügbarkeit und Versionen der Medienwerkzeuge prüfen.",
    )
    check.options.add_argument(
        "--json",
        action="store_true",
        help="Bericht mit englischen JSON-Schlüsseln ausgeben.",
    )
    check.set_defaults(handler=doctor)
    init = commands.add_parser(
        "init",
        prog="cineyml init",
        syntax="ORDNER",
        description="Legt ein eigenes Git-Repository in einem neuen oder leeren Ordner an.",
        help="Ein leeres Filmprojekt anlegen.",
    )
    init.add_argument("directory", help=argparse.SUPPRESS)
    init.set_defaults(handler=initialize)
    inspect = commands.add_parser(
        "validate",
        prog="cineyml validate",
        syntax="[ORDNER] [--cut FASSUNG] [--full]",
        description="Prüft Projektdateien, Schnittverweise und Git-Ausschlüsse. Der Ordner ist optional.",
        help="Das Filmprojekt prüfen.",
    )
    inspect.add_argument("directory", nargs="?", help=argparse.SUPPRESS)
    inspect.options.add_argument(
        "--full", action="store_true", help="Größe und SHA-256 aller Kandidaten vergleichen."
    )
    inspect.set_defaults(handler=validate)
    edition = movie.options.add_mutually_exclusive_group()
    movie.options.add_argument(
        "--solo",
        metavar="NAME",
        action="append",
        default=[],
        help="Mit --animatic nur diese Spur oder Gruppe hören. Wiederholbar.",
    )
    movie.options.add_argument(
        "--mute",
        metavar="NAME",
        action="append",
        default=[],
        help="Mit --animatic Spur oder Gruppe stummschalten. Wiederholbar, hat Vorrang vor Solo.",
    )
    edition.add_argument(
        "--approved",
        metavar="FASSUNG",
        help="Gesicherte Fassung mit allen Medienprüfungen ausgeben. Nicht mit --animatic kombinierbar.",
    )
    for group in (inspect.options, board.options, edition, source):
        group.add_argument(
            "--cut", metavar="FASSUNG", help="Fassungs-ID aus cuts wählen. Standard ist main."
        )
    script = commands.add_parser(
        "screenplay",
        prog="cineyml screenplay",
        syntax="BEFEHL",
        description="Drehbuch in Erzählreihenfolge lesen.",
        help="Szenen und Figuren anzeigen.",
    )
    script.set_defaults(handler=screenplay)
    actions = script.add_subparsers(title="Befehle", metavar="BEFEHL", dest="action", required=True)
    listing = actions.add_parser(
        "list",
        prog="cineyml screenplay list",
        syntax="[--json]",
        description="Zeigt Nummer, ID und Titel aller Szenen.",
        help="Szenen auflisten.",
    )
    listing.options.add_argument("--json", action="store_true", help="Szenen als JSON ausgeben.")
    for action, term, description in (
        ("show", "SZENEN-ID", "Handlung und Dialoge der Szene anzeigen."),
        ("character", "FIGUREN-ID", "Figur mit ihren Merkmalen anzeigen."),
    ):
        details = actions.add_parser(
            action,
            prog=f"cineyml screenplay {action}",
            syntax=term,
            description=description,
            help=description,
        )
        details.add_argument("id", help=argparse.SUPPRESS)
    return parser


def delivery_commands(commands):
    from .output import delivery

    group = commands.add_parser(
        "deliver",
        prog="cineyml deliver",
        syntax="BEFEHL",
        help="Master und Schnitt übergeben.",
        description="Abgenommene Fassung als Master, Sichtung, Tonspuren und OTIO-Schnitt abgeben oder erneut prüfen.",
    )
    actions = group.add_subparsers(title="Befehle", metavar="BEFEHL", dest="action", required=True)
    create = actions.add_parser(
        "create",
        prog="cineyml deliver create",
        syntax="FASSUNG [--width N] [--height N] [--fps RATE] [--color-space PROFIL] [--codec FORMAT] [--sample-rate HZ] [--language CODE=SPUR] [--subtitles SPRACHE] [--bake] [--json]",
        help="Abgabe erzeugen.",
        description="Die benannte Abnahme in einen neuen Ordner ausgeben. Vor der Bereitstellung Bild, Ton, Dateien und Prüfsummen prüfen.",
    )
    create.add_argument("id", help=argparse.SUPPRESS)
    create.options.add_argument(
        "--width", type=int, metavar="N", help="Masterbreite in Pixeln. Vorgabe aus der Abnahme."
    )
    create.options.add_argument(
        "--height", type=int, metavar="N", help="Masterhöhe in Pixeln. Vorgabe aus der Abnahme."
    )
    create.options.add_argument(
        "--fps",
        metavar="RATE",
        help="Zielbildrate, z. B. 24 oder 30000/1001. Standard ist die Rate der Fassung.",
    )
    create.options.add_argument(
        "--color-space",
        choices=("bt709", "smpte170m"),
        metavar="PROFIL",
        help="Zielprofil bt709 oder smpte170m. Standard ist das Ausgabeprofil der Abnahme.",
    )
    create.options.add_argument(
        "--codec",
        choices=("ffv1", "prores"),
        default="ffv1",
        metavar="FORMAT",
        help="ffv1 für verlustfreies Matroska (Standard) oder prores für ProRes 4444 in MOV.",
    )
    create.options.add_argument(
        "--sample-rate",
        type=int,
        metavar="HZ",
        help="44100, 48000, 88200, 96000 oder 192000 Hz. Standard ist die Rate der Fassung.",
    )
    create.options.add_argument(
        "--language",
        metavar="CODE=SPUR",
        action="append",
        default=[],
        help="Dialogspur zusätzlich als Sprachdatei ausgeben, etwa de=stimme. Wiederholbar.",
    )
    create.options.add_argument(
        "--subtitles",
        metavar="SPRACHE",
        action="append",
        default=[],
        help="Untertitel der Sprache als SRT beilegen. Wiederholbar.",
    )
    create.options.add_argument(
        "--bake",
        action="store_true",
        help="Nicht übertragbare Effekte im OTIO-Schnitt durch gerenderte Anteile ersetzen. Ohne Angabe nur Einschränkungen melden.",
    )
    check = actions.add_parser(
        "check",
        prog="cineyml deliver check",
        syntax="ABGABE [--json]",
        help="Abgabe prüfen.",
        description="Bestand, Abnahme, Dateien, Masterprofil und Prüfsummen einer Abgabe erneut prüfen. Keine Dateien ändern.",
    )
    check.add_argument("folder", help=argparse.SUPPRESS)
    for action in (create, check):
        action.options.add_argument(
            "--json",
            action="store_true",
            help="Projektpfad und vollständigen Prüfbericht als JSON ausgeben.",
        )
        action.set_defaults(handler=delivery.execute)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.locations and args.command in ("doctor", "init"):
            raise ProjectError(f"{args.command} akzeptiert kein --project.")
        if len(args.locations) > 1 or (
            args.locations and args.command == "validate" and args.directory is not None
        ):
            raise ProjectError("Projektordner doppelt angegeben. Verwende nur eine Projektangabe.")
        args.project = args.locations[0] if args.locations else getattr(args, "directory", None)
        return args.handler(args)
    except ProjectError as exc:
        print(protected(f"Fehler – {exc}"), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Fehler – Dateizugriff fehlgeschlagen (Systemfehler {exc.errno}).", file=sys.stderr)
        return 1
