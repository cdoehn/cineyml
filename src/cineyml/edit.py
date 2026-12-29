"""Small, validated edits to the screenplay, timelines and local prompts."""

import io
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import LiteralScalarString

from . import editions
from .cut import arrange
from .generation.adapters import protected
from .generation.ledger import locked
from .generation.model import Production
from .project.data import Field, ProjectError, load_yaml, sync_directory
from .project.loader import open_project
from .project.paths import resolve
from .sound import mix
from .sources import resolve_clips
from .timeline import _expand

LEVELS = (
    "film",
    "act",
    "sequence",
    "scene",
    "beat",
    "shot",
    "prompt",
    "job",
    "character",
    "bible",
    "encoding",
    "mastering",
)


def _yaml():
    parser = YAML(typ="rt")
    parser.preserve_quotes = True
    parser.width = 4096
    return parser


def _document(text, name):
    load_yaml(None, name, text=text)
    try:
        return _yaml().load(text)
    except (YAMLError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise ProjectError(f"Cannot safely edit {name}.") from exc


def _dump(data):
    stream = io.StringIO()
    _yaml().dump(data, stream)
    return stream.getvalue()


def _guard_aliases(doc, *targets):
    """Editing a shared mapping or list would silently change its other uses."""
    ids = {id(t) for t in targets if t is not None}
    seen = set()
    pending = [doc]
    while pending:
        item = pending.pop()
        if not isinstance(item, (list, dict)):
            continue
        if id(item) in seen:
            if id(item) in ids:
                raise ProjectError(
                    "Edit target is shared by a YAML alias. Split it before editing."
                )
            continue
        seen.add(id(item))
        pending.extend(item.values() if isinstance(item, dict) else item)


def _validate(root, proposed):
    first = open_project(str(root), proposed=proposed)
    for project in [
        first,
        *(
            open_project(str(root), name, proposed=proposed)
            for name in first.manifest.value.get("cuts", {})
        ),
    ]:
        project.metadata_only = project.portable
        clips, notes, _ = resolve_clips(project, "validate", inspect_only=project.portable)
        cut = arrange(project, clips, notes)
        mix(cut)
        if project.review:
            editions.review(project, cut)
        Production(project).validate()
        from .variants import check_all

        check_all(project)
        if not project.portable:
            project.check_git()


def _commit(project, changes, originals):
    # A new auxiliary file is linked first. Publish the reference to it last.
    with ExitStack() as cleanup:
        staged = {}
        for path, text in changes.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="w", dir=path.parent, encoding="utf-8", delete=False
            ) as out:
                temp = Path(out.name)
                cleanup.callback(temp.unlink, missing_ok=True)
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
                staged[path] = temp
        for path in changes:
            if resolve(project.root, Field(str(path.relative_to(project.root)), "edit")) != path:
                raise ProjectError("Edit target changed.")
            if path in originals and path.read_bytes() != originals[path]:
                raise ProjectError("Document changed during edit.")
        with ExitStack() as rollback:
            for path, temp in staged.items():
                if path not in originals:
                    os.link(temp, path)
                    rollback.callback(path.unlink, missing_ok=True)
                    sync_directory(path.parent)
            for path, temp in staged.items():
                if path in originals:
                    os.chmod(temp, path.stat().st_mode & 0o777)
                    os.replace(temp, path)
            rollback.pop_all()
        for parent in {p.parent for p in changes}:
            sync_directory(parent)


def _patch(project, args):
    if args.file is None:
        if not (args.before or args.after) or args.field:
            raise ProjectError("Supply --file PATH or --file - for stdin.")
        return {}
    if args.file == "-":
        raw = sys.stdin.buffer.read()
    else:
        raw = resolve(project.root, Field(args.file, "edit", "file")).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise ProjectError("Expected UTF-8 input.") from exc
    if args.field is not None:
        if not args.field.strip() or "\0" in text:
            raise ProjectError("Supply a field name and text without NUL characters.")
        return {args.field: LiteralScalarString(text) if "\n" in text else text}
    patch = _document(text, "edit input")
    if not isinstance(patch, dict):
        raise ProjectError("Expected a mapping of fields to update.")
    return patch


def _choose(project, args, originals, extra):
    def read(path):
        originals[path] = path.read_bytes()
        try:
            return _document(originals[path].decode("utf-8"), path.name)
        except UnicodeError as exc:
            raise ProjectError("Expected a UTF-8 document.") from exc

    if args.level in ("encoding", "mastering"):
        path = resolve(project.root, Field("cineyml.yml", "edit"))
        return path, read(path)
    if args.level == "bible":
        if "bible" not in project.manifest.value["files"]:
            if args.action == "get":
                raise ProjectError("No film bible.")
            path = project.root / "bible.yml"
            if os.path.lexists(path):
                raise ProjectError("Unbound bible.yml exists.")
            manifest = project.root / "cineyml.yml"
            extra[manifest] = read(manifest)
            extra[manifest]["files"]["bible"] = "bible.yml"
            return path, {"entries": []}
        path = resolve(project.root, project.file("bible"))
        data = read(path)
        for item in data.get("entries", []):
            if isinstance(item, str):
                sub = resolve(project.root, Field(item, "Bible"))
                entry = read(sub)
                if entry.get("id") == args.id:
                    return sub, entry
        return path, data
    kind = {"shot": "timeline", "prompt": "generation", "job": "generation"}.get(
        args.level, "screenplay"
    )
    if kind == "generation" and kind not in project.manifest.value["files"]:
        if args.action == "get":
            raise ProjectError("No generation document.")
        manifest = resolve(project.root, Field("cineyml.yml", "edit"))
        doc = read(manifest)
        path = project.root / "generation.yml"
        if os.path.lexists(path):
            raise ProjectError("Existing generation.yml is not bound to files.generation.")
        _guard_aliases(doc, doc["files"])
        doc["files"]["generation"] = "generation.yml"
        extra[manifest] = doc
        return path, {"prompts": []}
    entry = resolve(project.root, project.file(kind))
    if kind != "timeline":
        return entry, read(entry)
    # Includes and single-shot 'use' files are editable only when bound to this cut.
    list(_expand(project))
    paths = {
        resolve(project.root, Field(key, "edit")) for key in project.inputs if key != "cineyml.yml"
    }
    if args.timeline:
        path = resolve(project.root, Field(args.timeline, "edit", "timeline"))
        if path not in paths:
            if (
                args.action == "get"
                or os.path.lexists(path)
                or not path.is_relative_to(project.root / "timeline")
                or path.suffix not in (".yml", ".yaml")
            ):
                raise ProjectError(
                    "Use a linked timeline or create a new YAML file under timeline/."
                )
            doc = read(entry)
            _guard_aliases(doc, doc["timeline"])
            doc["timeline"].append({"include": args.timeline})
            extra[entry] = doc
            return path, {"timeline": []}
        return path, read(path)
    matches = [
        p
        for p in paths
        if any(row.value.get("id") == args.id for row in load_yaml(p, p.name)["timeline"].items())
    ]
    if len(matches) > 1:
        raise ProjectError("Ambiguous shot. Specify --timeline.")
    target = matches[0] if matches else entry
    return target, read(target)


def _rows(doc, args):
    if args.level == "beat":
        index = _index(doc["scenes"], args.scene)
        if index is None:
            raise ProjectError("Unknown scene for beat.")
        return doc["scenes"][index].setdefault("beats", [])
    if args.level == "bible":
        return doc.setdefault("entries", [])
    key = "timeline" if args.level == "shot" else args.level + "s"
    return doc.setdefault(key, [])


def _index(rows, name):
    found = [i for i, row in enumerate(rows) if isinstance(row, dict) and row.get("id") == name]
    if len(found) > 1:
        raise ProjectError("Ambiguous ID in the selected document.")
    return found[0] if found else None


def _edit(project, args):
    if (args.level in ("film", "encoding", "mastering")) != (args.id is None) or (
        args.id is not None and not args.id.strip()
    ):
        raise ProjectError("Supply an ID except for film, encoding or mastering.")
    if (args.level == "beat") != (args.scene is not None):
        raise ProjectError("Use --scene SCENE-ID for beats only.")
    if (
        args.timeline
        and args.level != "shot"
        or args.cut
        and args.level not in ("shot", "mastering")
    ):
        raise ProjectError("Use --timeline and --cut only for shots.")
    originals = {}
    docs = {}
    path, doc = _choose(project, args, originals, docs)
    docs[path] = doc
    if args.level in ("encoding", "mastering"):
        rows = None
        row = doc.setdefault(args.level, {})
    elif args.level == "bible" and doc.get("id") == args.id:
        rows = None
        row = doc
    elif args.level == "film":
        rows = None
        row = doc["screenplay"]
    else:
        rows = _rows(doc, args)
        index = _index(rows, args.id)
        if index is None:
            if args.action == "get" or args.file is None:
                raise ProjectError("Unknown entry.")
            row = {"id": args.id}
            rows.append(row)
        else:
            row = rows[index]
    result = dict(level=args.level, file=str(path.relative_to(project.root)), entry=row)
    if (
        args.action == "get"
        and project.portable
        and args.level in ("bible", "scene", "shot", "character")
    ):
        from .sheets import collect
        from .subjects import Library

        project.metadata_only = True
        library = Library(project)
        states = {}
        if args.level in ("scene", "shot"):
            from .direction import Bible
            from .screenplay import read_screenplay

            bible = Bible(read_screenplay(project), library.catalog)
            states = (
                bible._context(ref := Field(row, "story"), bible.scenes[row["scene"]])[1]
                if args.level == "shot"
                else bible.scenes[args.id][1]
            )
        studies = [
            s
            for k, entry in library.entries.items()
            if (args.level != "bible" or k == args.id)
            and (args.level != "character" or args.id == entry.value.get("character"))
            for s in collect(
                library.catalog, entry, states.get(k, {}).get("state"), entries=library.entries
            )
        ]
        if studies:
            result["character_sheets"] = studies
        project.metadata_only = False
    if args.action == "get" and (args.resolve_references or args.include_ancestors):
        from .assets import Catalog
        from .generation.references import expand_prompt, links, story

        catalog = Catalog(project)
        ref = load_yaml(None, result["file"], text=_dump(row))
        if args.level == "prompt":
            refs = expand_prompt(catalog, ref, True)
        elif args.level == "bible":
            refs = links(catalog, ref, bible=True, verify=True)
        else:
            refs = story(catalog, args.level, ref, ancestors=args.include_ancestors, verify=True)
        result["resolved_references"] = refs
    if args.action == "set":
        _guard_aliases(doc, rows, row)
        patch = _patch(project, args)
        if "id" in patch:
            raise ProjectError("Use the positional ID, not an id field.")
        before = dict(row)
        for key, value in patch.items():
            if value is None:
                row.pop(key, None)
            else:
                row[key] = value
        anchor = args.before or args.after
        if anchor is not None:
            if rows is None or anchor == args.id:
                raise ProjectError("Choose a different entry in the same list.")
            numbered = args.level == "scene" and any("number" in r for r in rows)
            rows.remove(row)
            if numbered:
                rows.sort(key=lambda r: r.get("number", 0))
            pos = _index(rows, anchor)
            if pos is None:
                raise ProjectError("Unknown order anchor in this document.")
            rows.insert(pos + int(args.after is not None), row)
            if numbered:
                for n, scene in enumerate(rows, 1):
                    scene["number"] = n
            result["order"] = [r.get("id", r.get("include", r.get("use"))) for r in rows]
        changes = {p: _dump(d) for p, d in docs.items()}
        _validate(project.root, changes)
        if args.level == "bible":
            result["affected_prompts"] = [
                name
                for name, pr in Production(project).prompts.items()
                if any(
                    r.get("entry") == args.id
                    for r in [*pr.value.get("references", []), *pr.value.get("subjects", [])]
                )
            ]
        result.update(
            dry_run=args.dry_run,
            previous=before,
            files=[str(p.relative_to(project.root)) for p in changes],
        )
        if not args.dry_run:
            _commit(project, changes, originals)
    print(
        protected(
            json.dumps(result, ensure_ascii=False, indent=None if args.json else 2, default=str)
        )
    )
    return 0


def execute(args):
    project = open_project(args.project, args.cut)
    with locked(project):
        project = open_project(args.project, args.cut)
        try:
            return _edit(project, args)
        except ProjectError:
            raise
        except (
            KeyError,
            AttributeError,
            TypeError,
            IndexError,
            ValueError,
            RecursionError,
            OverflowError,
            YAMLError,
        ) as exc:
            raise ProjectError(
                "Cannot edit this document. Check its structure with validate."
            ) from exc


def register(commands):
    group = commands.add_parser(
        "edit",
        prog="cineyml edit",
        syntax="COMMAND",
        description="Read or safely update a story level, prompt or production job without rendering.",
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action, desc in (
        ("get", "Read a single entry in the working project."),
        ("set", "Create or patch an entry. Validate all cuts before saving."),
    ):
        syntax = "LEVEL [ENTRY] [--scene ID] [--timeline PATH] [--cut ID] [--json]"
        if action == "set":
            syntax += " [--file PATH] [--field NAME] [--before ID | --after ID] [--dry-run]"
        parser = actions.add_parser(
            action, prog=f"cineyml edit {action}", syntax=syntax, description=desc
        )
        parser.add_argument("level", choices=LEVELS)
        parser.add_argument("id", nargs="?")
        opts = parser.options
        if action == "get":
            parser.syntax += " [--resolve-references] [--include-ancestors]"
            opts.add_argument(
                "--resolve-references",
                action="store_true",
                help="Verify and expand authored research links.",
            )
            opts.add_argument(
                "--include-ancestors",
                action="store_true",
                help="Include the film, act, sequence, scene and assigned beats in context order.",
            )
        opts.add_argument("--scene", metavar="ID", help="Parent scene, required for beats.")
        opts.add_argument(
            "--timeline",
            metavar="PATH",
            help="Linked shot file. Set can create a new file under timeline/.",
        )
        opts.add_argument(
            "--cut", metavar="ID", help="Working cut for shot lookup. Defaults to main."
        )
        opts.add_argument(
            "--json", action="store_true", help="Emit compact JSON instead of indented JSON."
        )
        if action == "set":
            opts.add_argument(
                "--file",
                metavar="PATH",
                help="UTF-8 YAML mapping, relative to the project. Use - for stdin.",
            )
            opts.add_argument(
                "--field", metavar="NAME", help="Read the input as literal text for one field."
            )
            order = opts.add_mutually_exclusive_group()
            for op in ("before", "after"):
                order.add_argument(
                    "--" + op,
                    metavar="ID",
                    help=f"Place the entry {op} this sibling. Renumber numbered scenes.",
                )
            opts.add_argument(
                "--dry-run",
                action="store_true",
                help="Report the proposed change without writing anything.",
            )
        parser.set_defaults(handler=execute)
