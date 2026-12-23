"""Deutsche CLI für die Medienproduktion."""

import argparse
import json
import sys

from ..project.loader import open_project
from .adapters import protected
from .engine import Engine
from .model import Production


def _print(data):
    print(protected(json.dumps(data, ensure_ascii=False, indent=2)))


def execute(args):
    project = open_project(args.project)
    if args.command in ("prompt", "job"):
        model = Production(project)
        if args.action == "show":
            entry = model.entry(args.command, args.id)
            if args.json:
                _print(entry.value)
            else:
                print("Prompt" if args.command == "prompt" else "Auftrag", protected(args.id))
                _print(entry.value)
        else:
            entries = model.prompts if args.command == "prompt" else model.jobs
            if args.json:
                _print({args.command + "s": [item.value for item in entries.values()]})
            else:
                for key, item in entries.items():
                    label = (
                        item.value["type"] if args.command == "prompt" else item.value["operation"]
                    )
                    print(protected(f"{key} · {label}"))
                if not entries:
                    print("Keine Einträge vorhanden.")
        return 0
    engine = Engine(project)
    options = {}
    if args.command == "element":
        if args.action in ("list", "show"):
            from .elements import binding

            model = Production(project)
            rows = [
                binding(model, k) for k in (model.elements if args.action == "list" else [args.id])
            ]
            if args.json:
                _print({"elements": rows})
            else:
                for row in rows:
                    print(
                        protected(
                            f"{row['alias']} · {row['kind']} · {row['local_id']} · {row['account']} · {row.get('element_id', 'nicht zugeordnet')} · {row.get('pending', '')}"
                        )
                    )
                if not rows:
                    print("Keine Elemente vorhanden.")
            return 0
        options = {"element": args.action, "confirm": getattr(args, "confirm", None)}
    if args.command in ("generate", "element") and args.dry_run:
        request = engine.preview(args.id, **options)
        if not args.json:
            print("Probelauf · Aufgelöster Auftrag ohne Versand")
        _print(request)
        if not request["budget"]["allowed"]:
            print("Fehler – " + request["budget"]["reason"], file=sys.stderr)
            return 1
        return 0
    if args.command in ("generate", "element"):
        run = engine.generate(args.id, **options)
    elif args.action == "costs":
        report = engine.costs()
        if args.json:
            _print(report)
        else:
            if not report["orders"]:
                print("Keine externen Bestellungen.")
            for row in report["orders"]:
                print(
                    protected(
                        f"{row['run']} · {row['job']} · {row['adapter']} · {row['account']} · {row['status']} · {row['currency'] or 'Währung unbekannt'} · Ist {row['cost'] or 'unbekannt'} · gebunden {row['reserved'] or ('unbekannt' if row['unknown'] else '0')} · Schätzung {row['estimate'] or 'unbekannt'}"
                    )
                )
            for code, row in report["totals"].items():
                print(
                    f"Summe {code} · Ist {row['actual']} · gebunden {row['reserved']} · Schätzung {row['estimated']} · unbekannt {row['unknown']}"
                )
        return 0
    elif args.action == "status":
        run = engine.ledger.load(args.id)
    else:
        run = engine.resume(args.id)
    if args.json:
        _print({"run": run})
    else:
        detail = (
            f"Element {run.get('element_id', 'offen')}"
            if run.get("element")
            else f"Varianten {len(run['candidates'])}/{run['requested_candidate_count']}"
        )
        print(protected(f"Lauf {run['id']} · {run['job']} · {run['status']} · {detail}"))
        for candidate in run["candidates"]:
            print(protected(f"Kandidat · {candidate}"))
        if run.get("error"):
            print(protected(f"Hinweis – {run['error']}"))
        if run["status"] in ("running", "submitted", "submission_unknown"):
            print(f"Fortsetzen mit cineyml run resume {run['id']}")
    if (
        run["status"] in ("failed", "partially_completed", "submission_unknown")
        and getattr(args, "action", None) != "status"
    ):
        print(
            protected(f"Fehler – {run.get('error') or 'Lauf nicht abgeschlossen.'}"),
            file=sys.stderr,
        )
        return 1
    return 0


def _options(parser, needs_id):
    if needs_id:
        parser.add_argument("id", help=argparse.SUPPRESS)
    parser.options.add_argument(
        "--json", action="store_true", help="Strukturierte Daten als JSON ausgeben."
    )


def production_commands(commands):
    groups = {
        "element": (
            "Kling-Elemente für Figuren und Szenen verwalten.",
            [
                ("list", "", "Lokale Zuordnungen des aktiven Kontos anzeigen."),
                ("show", "ALIAS", "Lokale Zuordnung zum externen Element anzeigen."),
                (
                    "create",
                    "ALIAS [--dry-run]",
                    "Element aus freigegebenen Ansichten anlegen. Kann Kosten verursachen.",
                ),
                (
                    "delete",
                    "ALIAS --confirm KONTO:ID [--dry-run]",
                    "Externes Element unwiderruflich löschen. Lokale Daten bleiben erhalten.",
                ),
            ],
        ),
        "prompt": (
            "Prompts anzeigen.",
            [
                ("list", "", "Prompts mit Art anzeigen."),
                ("show", "PROMPT-ID", "Prompt samt Text anzeigen."),
            ],
        ),
        "job": (
            "Produktionsaufträge anzeigen.",
            [
                ("list", "", "Aufträge mit Operation anzeigen."),
                ("show", "JOB-ID", "Auftragsdefinition anzeigen."),
            ],
        ),
        "run": (
            "Produktionsläufe und Kosten prüfen.",
            [
                ("status", "LAUF-ID", "Gespeicherten Lauf ohne Anbieterabfrage anzeigen."),
                ("costs", "", "Istkosten, gebundene Beträge und Schätzungen anzeigen."),
                (
                    "resume",
                    "LAUF-ID",
                    "Lauf beim ursprünglichen Konto fortsetzen. Weitere Varianten können Kosten verursachen.",
                ),
            ],
        ),
    }
    for name, (description, entries) in groups.items():
        group = commands.add_parser(
            name, prog=f"cineyml {name}", syntax="BEFEHL", help=description, description=description
        )
        group.set_defaults(handler=execute)
        actions = group.add_subparsers(
            title="Befehle", metavar="BEFEHL", dest="action", required=True
        )
        for action, args, help_text in entries:
            child = actions.add_parser(
                action,
                prog=f"cineyml {name} {action}",
                syntax=(args + " [--json]").strip(),
                description=help_text,
                help=help_text,
            )
            _options(child, bool(args))
            if action in ("create", "delete"):
                child.options.add_argument(
                    "--dry-run", action="store_true", help="Nur prüfen, keine Anfrage senden."
                )
            if action == "delete":
                child.options.add_argument(
                    "--confirm",
                    required=True,
                    metavar="KONTO:ID",
                    help="Kontokennung und externe Element-ID bestätigen.",
                )
    parser = commands.add_parser(
        "generate",
        prog="cineyml generate",
        syntax="JOB-ID [--dry-run] [--json]",
        description="Erzeugt neue Kandidaten. Onlineaufträge können Geld kosten. Keine automatische Auswahl oder Freigabe.",
        help="Produktionsauftrag prüfen oder ausführen.",
    )
    parser.set_defaults(handler=execute)
    parser.options.add_argument(
        "--dry-run",
        action="store_true",
        help="Auflösung und Budget prüfen, ohne Dienst oder Synthese aufzurufen.",
    )
    _options(parser, True)
