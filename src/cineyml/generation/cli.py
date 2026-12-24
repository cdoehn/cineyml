"""Media production CLI."""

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
            if getattr(args, "resolve_references", False):
                from ..assets import Catalog as ReferenceCatalog
                from .references import expand_prompt

                entry.value["resolved_references"] = expand_prompt(
                    ReferenceCatalog(project), entry, True
                )
            if args.json:
                _print(entry.value)
            else:
                print("Prompt" if args.command == "prompt" else "Job", protected(args.id))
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
                    print("No entries.")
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
                            f"{row['alias']} · {row['kind']} · {row['local_id']} · {row['account']} · {row.get('element_id', 'unassigned')} · {row.get('pending', '')}"
                        )
                    )
                if not rows:
                    print("No elements.")
            return 0
        options = {"element": args.action, "confirm": getattr(args, "confirm", None)}
    if args.command in ("generate", "element") and args.dry_run:
        request = engine.preview(args.id, **options)
        if not args.json:
            print("Dry run · Resolved request without submission")
        _print(request)
        if not request["budget"]["allowed"]:
            print("Error – " + request["budget"]["reason"], file=sys.stderr)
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
                print("No external orders.")
            for row in report["orders"]:
                print(
                    protected(
                        f"{row['run']} · {row['job']} · {row['adapter']} · {row['account']} · {row['status']} · {row['currency'] or 'Unknown currency'} · actual {row['cost'] or 'unknown'} · reserved {row['reserved'] or ('unknown' if row['unknown'] else '0')} · estimate {row['estimate'] or 'unknown'}"
                    )
                )
            for code, row in report["totals"].items():
                print(
                    f"Total {code} · actual {row['actual']} · reserved {row['reserved']} · estimate {row['estimated']} · unknown {row['unknown']}"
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
            f"Element {run.get('element_id', 'pending')}"
            if run.get("element")
            else f"variants {len(run['candidates'])}/{run['requested_candidate_count']}"
        )
        print(protected(f"Run {run['id']} · {run['job']} · {run['status']} · {detail}"))
        for candidate in run["candidates"]:
            print(protected(f"Candidate · {candidate}"))
        if run.get("error"):
            print(protected(f"Note – {run['error']}"))
        if run["status"] in ("running", "submitted", "submission_unknown"):
            print(f"Resume with cineyml run resume {run['id']}")
    if (
        run["status"] in ("failed", "partially_completed", "submission_unknown")
        and getattr(args, "action", None) != "status"
    ):
        print(
            protected(f"Error – {run.get('error') or 'Run did not complete.'}"),
            file=sys.stderr,
        )
        return 1
    return 0


def _options(parser, needs_id):
    if needs_id:
        parser.add_argument("id", help=argparse.SUPPRESS)
    parser.options.add_argument("--json", action="store_true", help="Print the result as JSON.")


def production_commands(commands):
    groups = {
        "element": (
            "Manage reusable Kling elements for characters and scenes.",
            [
                ("list", "", "List local element bindings for the active account."),
                (
                    "show",
                    "ALIAS",
                    "Show the account, external ID or pending run linked to a local alias.",
                ),
                (
                    "create",
                    "ALIAS [--dry-run]",
                    "Create an element from approved reference images. This may incur charges.",
                ),
                (
                    "delete",
                    "ALIAS --confirm ACCOUNT:ID [--dry-run]",
                    "Permanently delete the remote element. Local project data stays intact.",
                ),
            ],
        ),
        "prompt": (
            "Inspect prompts for media generation.",
            [
                ("list", "", "List prompt IDs and types."),
                (
                    "show",
                    "PROMPT-ID",
                    "Show the prompt text, negative prompt, tags and ordered local references.",
                ),
            ],
        ),
        "job": (
            "Inspect production jobs before running them.",
            [
                ("list", "", "List job IDs and their operations."),
                ("show", "JOB-ID", "Show the stored job definition, inputs and target asset."),
            ],
        ),
        "run": (
            "Track production runs, review costs and resume interrupted work.",
            [
                ("status", "RUN-ID", "Read a saved run without contacting the provider."),
                ("costs", "", "Report actual, reserved and estimated costs by currency."),
                (
                    "resume",
                    "RUN-ID",
                    "Resume a run on its original account. Additional variants may incur charges.",
                ),
            ],
        ),
    }
    for name, (description, entries) in groups.items():
        group = commands.add_parser(
            name,
            prog=f"cineyml {name}",
            syntax="COMMAND",
            help=description,
            description=description,
        )
        group.set_defaults(handler=execute)
        actions = group.add_subparsers(
            title="Commands", metavar="COMMAND", dest="action", required=True
        )
        if name == "job":
            from .parameters import register

            register(actions)
        for action, args, help_text in entries:
            child = actions.add_parser(
                action,
                prog=f"cineyml {name} {action}",
                syntax=(args + " [--json]").strip(),
                description=help_text,
                help=help_text,
            )
            _options(child, bool(args))
            if name == "prompt" and action == "show":
                child.syntax += " [--resolve-references]"
                child.options.add_argument(
                    "--resolve-references",
                    action="store_true",
                    help="Verify media and expand entry and state links in authored order.",
                )
            if action in ("create", "delete"):
                child.options.add_argument(
                    "--dry-run",
                    action="store_true",
                    help="Check the request locally without contacting the provider.",
                )
            if action == "delete":
                child.options.add_argument(
                    "--confirm",
                    required=True,
                    metavar="ACCOUNT:ID",
                    help="Confirm the account and remote element ID, for example studio:42.",
                )
    parser = commands.add_parser(
        "generate",
        prog="cineyml generate",
        syntax="JOB-ID [--dry-run] [--json]",
        description="Generate new candidates without selecting or approving them. Online jobs may incur charges.",
        help="Check or run a production job.",
    )
    parser.set_defaults(handler=execute)
    parser.options.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve inputs and check the budget without contacting the provider or starting synthesis.",
    )
    _options(parser, True)
