"""Inspect a character independently from any external element account."""

import copy
import json

from . import edit, sheets
from .commands import emit, group, leaf
from .generation.ledger import locked
from .project.data import Field, ProjectError
from .project.loader import open_project
from .project.paths import resolve
from .subjects import Library

SELECTORS = [
    ("--sheet ID", "Limit the result to one local sheet ID."),
    ("--view NAME", "Choose one declared panel. Requires --sheet on subject show."),
    ("--draft", "Use the selected draft explicitly."),
    ("--revision N", "Pin a numbered sheet revision.", dict(type=int)),
    ("--shot ID", "Use effective scene and shot states."),
    ("--cut ID", "Choose the working cut for --shot. Default main."),
]


def register(commands):
    root = group(
        commands, "sheet", "Manage independent body, face and detail studies in the film bible."
    )
    entry = ("entry", "ENTRY", "Character bible ID.")
    key = ("sheet", "SHEET", "Local sheet ID.")
    state = ("--state ID", "Choose a character state. Default base.")
    dry = ("--dry-run", "Validate and print the proposed change without saving.")
    select = [state, *SELECTORS[1:]]
    leaf(
        root,
        "list",
        "List studies, their origins and gaps.",
        "traveller --json",
        execute,
        [entry],
        [state, *SELECTORS[-2:]],
    )
    leaf(
        root,
        "show",
        "Show approved panels or a requested draft.",
        "traveller identity --view front",
        execute,
        [entry, key],
        select,
    )
    leaf(
        root,
        "check",
        "Check declared views and landmark ratios on demand.",
        "traveller identity --four",
        execute,
        [entry, key],
        [
            *select,
            ("--four", "Also require four standard body or face views."),
            (
                "--tolerance RATIO",
                "Maximum relative span difference, default 0.05.",
                dict(type=float, default=0.05),
            ),
        ],
    )
    leaf(
        root,
        "compare",
        "Compare the approved sheet with its selected draft and history.",
        "traveller identity --json",
        execute,
        [entry, key],
        [state, *SELECTORS[-2:]],
    )
    leaf(
        root,
        "export",
        "Create a private printable study in a new HTML file.",
        "traveller identity --layout mobile",
        execute,
        [entry, key],
        [
            *select,
            (
                "--output FILE",
                "New HTML file in the output directory. Default study-SHEET-LAYOUT.html.",
            ),
            (
                "--layout MODE",
                "desktop (default) or mobile.",
                dict(choices=["desktop", "mobile"], default="desktop"),
            ),
        ],
    )
    leaf(
        root,
        "set",
        "Append a new draft or merge a panel patch into the current selection.",
        "traveller identity --file - --dry-run",
        execute,
        [entry, key],
        [
            state,
            ("--file FILE", "Project YAML mapping or - for stdin.", dict(required=True)),
            ("--view NAME", "Patch only this panel."),
            dry,
        ],
    )
    leaf(
        root,
        "select",
        "Select a revision without replacing the approval.",
        "traveller identity --revision 2",
        execute,
        [entry, key],
        [state, ("--revision N", "Existing revision number.", dict(type=int, required=True)), dry],
    )
    leaf(
        root,
        "approve",
        "Approve the selected sheet revision only.",
        "traveller identity --dry-run",
        execute,
        [entry, key],
        [state, dry],
    )


def state_for(project, entry, args):
    if not getattr(args, "shot", None):
        return args.state
    if args.state:
        raise ProjectError("Choose --state or --shot.")
    from .sources import resolve_clips

    project.metadata_only = True
    clips = resolve_clips(project, "validate", inspect_only=True)[0]
    for clip in clips:
        if clip.shot.id == args.shot:
            return clip.direction.states.get(entry, {}).get("state")
    raise ProjectError("Choose a shot occurrence ID in this cut.")


def change(lib, ref, args, op):
    project = lib.project
    path = resolve(project.root, Field(ref.file, "Character study"))
    before = path.read_bytes()
    doc = edit._document(before.decode(), ref.file)
    entry = next(
        (x for x in doc.get("entries", []) if isinstance(x, dict) and x.get("id") == args.entry),
        doc,
    )
    target = entry
    if args.state:
        if args.state not in entry.get("states", {}):
            raise ProjectError("Unknown character state.")
        target = entry["states"][args.state]
    rows = target.setdefault("character_sheets", [])
    old = next((r for r in rows if r["id"] == args.sheet), None)
    edit._guard_aliases(doc, entry, target, rows, old)
    inherited = next((r for r in entry.get("character_sheets", []) if r["id"] == args.sheet), None)
    source = old or inherited
    if not source and op != "set":
        raise ProjectError("Unknown sheet.")
    versions, selected, approved = (
        sheets.revisions(Field(json.loads(json.dumps(source)), ref.file))
        if source
        else ({}, None, None)
    )

    def pin(item, draft):
        for row in (item, *item.get("views", {}).values()):
            if "asset" in row and "candidate" not in row:
                asset = lib.catalog.get_asset(row["asset"]).value
                candidate = (
                    asset.get("selection", {}).get("candidate") if draft else None
                ) or asset.get("approval", {}).get("candidate")
                if candidate:
                    row["candidate"] = candidate

    for item in versions.values():
        pin(item, False)
    if op == "set":
        args.field = None
        patch = json.loads(json.dumps(edit._patch(project, args)))
        if "id" in patch:
            raise ProjectError("Use the positional ID.")
        data = copy.deepcopy(versions[selected]) if selected else {"id": args.sheet}
        dest = data.setdefault("views", {}).setdefault(args.view, {}) if args.view else data
        if set(patch) & {"asset", "media"}:
            for field in sheets.SOURCE:
                dest.pop(field, None)
        for k, v in patch.items():
            if v is None:
                dest.pop(k, None)
            else:
                dest[k] = v
        selected = max(versions, default=0) + 1
        sheets.definition(lib.catalog, Field(data, ref.file), lib.entries, True)
        pin(data, True)
        versions[selected] = data
    elif op == "select":
        if args.revision not in versions:
            raise ProjectError("Unknown sheet revision.")
        selected = args.revision
    else:
        sheet = sheets.definition(lib.catalog, Field(versions[selected], ref.file), lib.entries)
        if sheet["missing"]:
            raise ProjectError("Missing sheet views. Complete the selected revision first.")
        approved = selected
    updated = dict(
        id=args.sheet,
        selected=selected,
        revisions=[
            dict(revision=n, **{k: v for k, v in r.items() if k != "id"})
            for n, r in versions.items()
        ],
    )
    if approved:
        updated["approved"] = approved
    if old:
        rows[rows.index(old)] = updated
    else:
        rows.append(updated)
    proposed = {path: edit._dump(doc)}
    edit._validate(project.root, proposed)
    if not args.dry_run:
        edit._commit(project, proposed, {path: before})
    return emit(args, dict(dry_run=args.dry_run, previous=source, sheet=updated))


def show(lib, args, op):
    subject = lib.entries.get(args.entry)
    if not subject or subject.value.get("kind") != "character":
        raise ProjectError("Choose a character bible entry.")
    state = state_for(lib.project, args.entry, args)
    draft = getattr(args, "draft", False)
    rev = getattr(args, "revision", None)
    if rev is not None and (draft or rev < 1):
        raise ProjectError("Choose a positive revision or --draft.")
    key = getattr(args, "sheet", None)
    data = sheets.collect(
        lib.catalog,
        subject,
        state,
        draft=draft,
        only=key,
        revision=rev,
        history=op == "compare" or op == "export" and not args.view and rev is None and not draft,
        entries=lib.entries,
    )
    if op == "list":
        return emit(args, data)
    result = data[0]
    if op == "compare":
        result["selection"] = sheets.collect(
            lib.catalog, subject, state, draft=True, only=key, entries=lib.entries
        )[0]
    if getattr(args, "view", None):
        isolated = len(result["panels"]) > 1
        result = sheets.narrow(result, args.view)
        result["requires_crop"] = isolated
    if op == "check":
        result["check"] = sheets.check(result, args.four, args.tolerance)
        emit(args, result)
        return int(
            not result["check"]["complete"] or result["check"]["scale"] == "outside_tolerance"
        )
    if op == "export":
        from .output.studies import export

        lib.project.metadata_only = False

        if result["missing"]:
            raise ProjectError("Missing approved view. Select --draft for a draft.")
        return emit(
            args,
            dict(output=export(lib.project, result, args), id=key, revision=result["revision"]),
        )
    return emit(args, result)


def execute(args):
    project = open_project(args.project, getattr(args, "cut", None))
    project.metadata_only = True
    op = args.operation.split()[-1]
    if op in ("set", "select", "approve"):
        with locked(project):
            lib = Library(project)
            if args.entry not in lib.entries:
                raise ProjectError("Unknown character.")
            try:
                return change(lib, lib.entries[args.entry], args, op)
            except (TypeError, AttributeError, KeyError, IndexError) as exc:
                raise ProjectError("Invalid sheet edit.") from exc
    return show(Library(project), args, op)
