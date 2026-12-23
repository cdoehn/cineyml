"""Konsolenbefehl für CineYML."""

import argparse
from importlib.metadata import version

from .diagnostics import environment_report
from .runtime import inspect_environment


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


def main(argv: list[str] | None = None) -> int:
    parser = Parser(
        prog="cineyml",
        color=False,
        syntax="[OPTION] BEFEHL",
        description="CineYML – Werkzeuge für lokale Filmprojekte.",
    )
    parser.options.add_argument(
        "--version",
        action="version",
        version=f"cineyml {version('cineyml')}",
        help="Installierte CineYML-Version anzeigen.",
    )
    commands = parser.add_subparsers(title="Befehle", metavar="BEFEHL", required=True)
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
    args = parser.parse_args(argv)
    return args.handler(args)
