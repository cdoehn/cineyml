"""Konsolenbefehl für CineYML."""

import argparse
import json
import sys
from importlib.metadata import version

from .diagnostics import environment_report
from .project.create import create
from .project.data import ProjectError
from .project.loader import check_assets, open_project
from .runtime import inspect_environment
from .screenplay import describe_character, describe_scene, read_screenplay, scene_title
from .timeline import load_shots


class Parser(argparse.ArgumentParser):
    def __init__(self, *, syntax: str, **kwargs):
        super().__init__(
            usage=argparse.SUPPRESS,
            add_help=False,
            allow_abbrev=False,
            **kwargs,
        )
        self.description = f"Aufruf  {self.prog} {syntax}\n\n{self.description}"
        self.formatter_class = argparse.RawDescriptionHelpFormatter
        self.options = self.add_argument_group("Optionen")
        self.options.add_argument("-h", "--help", action="help", help="Diese Hilfe anzeigen.")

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


def validate(args):
    project = open_project(args.project)
    script = read_screenplay(project)
    assets = check_assets(project, full=args.full)
    shots = load_shots(project, script, assets)
    project.check_git()
    if not shots:
        print(
            "Hinweis – Die Timeline ist leer. Ergänze vor dem Rendern mindestens eine Einstellung."
        )
    print(
        f"Geprüft – {project.manifest.value['project']['title']} · {len(script.scenes)} Szenen · {len(shots)} Einstellungen"
    )
    return 0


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


def main(argv: list[str] | None = None) -> int:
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
        syntax="[ORDNER] [--full]",
        description="Prüft Projektdateien, Schnittverweise und Git-Ausschlüsse. Der Ordner ist optional.",
        help="Das Filmprojekt prüfen.",
    )
    inspect.add_argument("directory", nargs="?", help=argparse.SUPPRESS)
    inspect.options.add_argument(
        "--full", action="store_true", help="Größe und SHA-256 aller Kandidaten vergleichen."
    )
    inspect.set_defaults(handler=validate)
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
    args = parser.parse_args(argv)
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
        print(f"Fehler – {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Fehler – Dateizugriff fehlgeschlagen (Systemfehler {exc.errno}).", file=sys.stderr)
        return 1
