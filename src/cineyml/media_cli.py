"""Offline commands for source notes and generation records."""

import sys
from contextlib import nullcontext

from . import edit, media_notes, provenance
from .assets import Catalog
from .commands import emit, group, leaf
from .generation.ledger import locked
from .project.data import Field, ProjectError, load_yaml
from .project.loader import open_project
from .project.paths import resolve


def register(parent):
    notes = group(parent, "note", "Review original media independently of the cut. Works offline.")
    origins = group(parent, "origin", "Inspect or attach generation inputs. Never submits a job.")
    media = ("media", "MEDIA", "Project media ID. No server or file path is needed.")
    note = ("note", "NOTE", "Stable note ID within this source.")
    fragment = (
        "--file FILE",
        "Read a UTF-8 YAML mapping from a project file or - for stdin.",
        dict(required=True),
    )
    dry = ("--dry-run", "Validate and print the proposed change without saving.")
    filters = [
        ("--media ID", "Restrict to notes on this source."),
        (
            "--scope SCOPE",
            "Exact scope (whole, picture or audio). Default all.",
            dict(choices=media_notes.SCOPES),
        ),
        (
            "--frame N",
            "Zero-based source frame. Includes full-source notes. Excludes --time.",
            dict(type=int),
        ),
        ("--time SECONDS", "Exact source seconds. Includes full-source notes. Excludes --frame."),
        ("--category NAME", "Exact category."),
        ("--status STATE", "Filter open or resolved notes.", dict(choices=("open", "resolved"))),
        ("--priority NAME", "Exact priority."),
        ("--tag TAG", "Match one tag."),
        ("--text TEXT", "Case-insensitive substring in note text."),
    ]
    for action, summary, example in [
        ("list", "List matching source notes. With no filters, show all notes.", "--media arrival"),
        ("search", "Search note text and metadata together.", "--text click --scope audio"),
        ("backlinks", "Find notes that directly reference the specified medium.", "arrival"),
    ]:
        pos = (
            [("target", "TARGET", "Referenced media ID. Follow one hop.")]
            if action == "backlinks"
            else []
        )
        leaf(notes, action, summary, example, execute, pos, filters)
    for action, summary in [
        ("add", "Create a note with text. Scope defaults to whole, status to open."),
        ("show", "Show one note with resolved source links and any attached origin."),
        ("update", "Patch one note. Use null to clear optional fields."),
        ("resolve", "Mark the note resolved. Keep its text and links."),
        ("reopen", "Restore open status. Keep its text and links."),
        ("remove", "Delete only this note. Originals and generation history stay intact."),
    ]:
        patch = action in ("add", "update")
        leaf(
            notes,
            action,
            summary,
            "arrival click" + (" --file note.yml" if patch else ""),
            execute,
            [media, note],
            ([fragment] if patch else []) + ([] if action == "show" else [dry]),
        )
    leaf(
        origins,
        "attach",
        "Attach a manual record or recover the matching result from a saved run.",
        "arrival --file origin.yml --dry-run",
        execute,
        [media],
        [
            fragment[:2],
            ("--run ID", "Use an existing project run. Choose exactly one of --run and --file."),
            ("--replace", "Replace an existing manual record only."),
            dry,
        ],
    )
    for action, summary in [
        ("show", "Show the saved prompt, settings, ordered inputs and missing information."),
        ("inputs", "List the recorded source inputs and their current dictionary status."),
        ("results", "Find all results that used this input directly."),
        (
            "draft",
            "Print a reusable copy of the input settings without run identity or submission.",
        ),
    ]:
        leaf(origins, action, summary, "arrival --json", execute, [media])


def _input(project, file):
    path = None if file == "-" else resolve(project.root, Field(file, "Command line", "file"))
    doc = load_yaml(path, "Media input", text=sys.stdin.read() if path is None else None)
    if not isinstance(doc.value, dict):
        doc.fail("Expected a mapping.")
    return doc.value


def _origin(args, action, catalog, doc):
    data = doc.get("media_origins", {})
    mid = args.media
    if action == "results":
        return {
            "results": [
                name
                for name, row in data.items()
                if any(item["media"] == mid for item in row.get("inputs", []))
            ]
        }
    row = data.get(mid)
    if action == "attach":
        if row and (not args.replace or row["source"] != "manual"):
            raise ProjectError("A generation record exists. Only manual records allow --replace.")
        if bool(args.file) == bool(args.run):
            raise ProjectError("Use exactly one of --file and --run.")
        row = (
            provenance.from_run(catalog, mid, args.run)
            if args.run
            else provenance.manual(catalog, _input(catalog.project, args.file))
        )
        doc.setdefault("media_origins", {})[mid] = row
    if not row:
        raise ProjectError(f"No generation record for {mid}.")
    if action == "draft":
        return provenance.draft(row)
    report = provenance.describe(row, catalog.project.dictionary)
    if action == "inputs":
        report["inputs"] = report.pop("record").get("inputs", [])
    return dict(media=mid, **report)


def _note(args, action, catalog, doc):
    from .generation.references import links

    if action in ("list", "search", "backlinks"):
        return dict(notes=list(media_notes.query(catalog, args)))
    mid = args.media
    groups = doc.setdefault("media_notes", {})
    items = groups.setdefault(mid, [])
    index = next((i for i, n in enumerate(items) if n["id"] == args.note), None)
    if (action == "add") != (index is None):
        raise ProjectError(
            f"Note {args.note} on {mid} "
            + ("already exists." if action == "add" else "does not exist.")
        )
    row = {"id": args.note} if index is None else dict(items[index])
    if action == "show":
        return dict(
            media=mid,
            note={"scope": "whole", "status": "open", **row},
            references=links(catalog, Field(row, "Note", args.note)),
            origin=doc["media_origins"][mid] if row.get("origin") else None,
        )
    if action == "remove":
        del items[index]
        if not items:
            del groups[mid]
        return dict(media=mid, removed=row)
    if action in ("resolve", "reopen"):
        row["status"] = "resolved" if action == "resolve" else "open"
    else:
        patch = _input(catalog.project, args.file)
        if "id" in patch:
            raise ProjectError("Specify the note ID on the command line.")
        if any(patch.get(k) is not None for k in media_notes.POSITIONS):
            for key in media_notes.POSITIONS:
                row.pop(key, None)
        for k, v in patch.items():
            if v is None:
                row.pop(k, None)
            else:
                row[k] = v
    if index is None:
        items.append(row)
    else:
        items[index] = row
    return dict(media=mid, note=row)


def execute(args):
    project = open_project(args.project)
    if not project.portable:
        raise ProjectError("Use media notes and generation records in a format 2.0 project.")
    project.metadata_only = True
    _, section, action = args.operation.split()
    writing = hasattr(args, "dry_run")
    with locked(project) if writing else nullcontext():
        catalog = Catalog(project)
        if getattr(args, "media", None) is not None and args.media not in project.dictionary:
            context = f" for note {args.note}" if hasattr(args, "note") else ""
            raise ProjectError(f"Unknown media ID {args.media}{context}.")
        doc = catalog.manifest.value
        if writing:
            path = resolve(project.root, project.file("assets"))
            before = project.inputs[project.file("assets").text()].encode()
            doc = edit._document(before.decode(), catalog.manifest.file)
            name = "media_notes" if section == "note" else "media_origins"
            group_data = doc.get(name, {})
            edit._guard_aliases(doc, group_data, group_data.get(args.media))
        result = (_origin if section == "origin" else _note)(args, action, catalog, doc)
        if writing:
            proposed = edit._dump(doc)
            new_project = open_project(args.project, proposed={path: proposed})
            new_project.metadata_only = True
            Catalog(new_project)
            if not args.dry_run:
                edit._commit(project, {path: proposed}, {path: before})
            result["dry_run"] = args.dry_run
    return emit(args, result)
