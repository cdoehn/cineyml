"""Storage setup, media transfer and migration commands."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from ..assets import Catalog
from ..commands import emit, group, leaf
from ..generation.ledger import locked
from ..project.data import ProjectError
from ..project.loader import open_project
from .connection import Registry, call, check_name
from .objects import cached, describe, export, record, scratch


def register(commands):
    srv = group(
        commands,
        "server",
        "Configure trusted OpenSSH hosts privately. Use public keys and ssh-agent.",
    )
    vol = group(
        commands, "volume", "Register or inspect remote directories, including removable storage."
    )
    med = group(
        commands, "media", "Manage original media, source notes and generation records by ID."
    )
    from .. import media_cli

    media_cli.register(med)
    place = group(med, "placement", "Control private write priority independently from the film.")
    source = group(med, "source", "Collect existing Kling results. No generation orders.")
    host = ("host", "HOST", "Trusted SSH host or alias from your personal SSH configuration.")
    volume = ("volume", "HOST/VOLUME", "Registered host and volume name separated by a slash.")
    mid = ("id", "ID", "Stable media ID in the film dictionary.")
    dry = ("--dry-run", "Preview the operation without publishing any changes.")
    apply = ("--apply", "Apply the changes after review.")
    submit = ("--submit", "Allow read-only provider requests. Never submit a generation job.")
    task = ("--task ID", "Existing generation or task ID.")
    selection = (
        ("--cut ID", "Choose a cut. Default main."),
        ("--scene ID", "Only include this scene."),
        ("--all", "Include unused takes and attachments."),
    )
    leaf(
        srv,
        "setup",
        "Provision a private home library over SSH and register it locally.",
        "studio",
        execute,
        [host],
        [
            ("--user USER", "Override the SSH user. Default follows OpenSSH."),
            ("--port PORT", "Override the SSH port.", dict(type=int)),
        ],
    )
    leaf(srv, "list", "List privately registered hosts without contacting them.", "--json", execute)
    for action, desc in [
        ("doctor", "Check the SSH host and its volumes."),
        ("attach", "Authorize a registered host for this project."),
        ("detach", "Remove a project binding without deleting data."),
        ("prefer", "Prefer a host for reads and new writes."),
    ]:
        leaf(srv, action, desc, "studio", execute, [host])
    leaf(srv, "status", "Check availability, capacity and writable targets.", "--json", execute)
    leaf(
        vol,
        "add",
        "Register an absolute directory on a trusted host.",
        "studio footage /srv/footage",
        execute,
        [
            host,
            ("alias", "NAME", "New volume alias."),
            ("root", "DIRECTORY", "Absolute directory on this server."),
        ],
        [
            ("--mount PATH", "Require this remote mount point."),
            ("--read-only", "Keep the archive unchanged."),
            (
                "--reserve-bytes N",
                "Keep a minimum number of bytes free.",
                dict(type=int, default=0),
            ),
        ],
    )
    leaf(vol, "list", "List a server's registered volumes.", "studio", execute, [host])
    leaf(
        vol,
        "doctor",
        "Check volume identity, mount and free space.",
        "studio/home",
        execute,
        [volume],
    )
    leaf(
        vol,
        "scan",
        "List remote import files and optionally refresh the private index.",
        "studio/home --dry-run",
        execute,
        [volume],
        [dry, apply],
    )
    leaf(
        med,
        "publish",
        "Retry publishing an existing output without registering it as a new source.",
        "output/film.mp4 --dry-run",
        execute,
        [("file", "OUTPUT", "File or delivery directory under the project output root.")],
        [dry, ("--only-volume HOST/VOLUME", "Restrict publication to one writable destination.")],
    )
    leaf(place, "show", "Show effective read and write orders.", "--json", execute)
    leaf(
        place,
        "set",
        "Prefer writable volumes in order, then use remaining eligible targets.",
        "studio/home",
        execute,
        [("targets", "HOST/VOLUME...", "One or more registered writable volumes.")],
    )
    leaf(
        med, "show", "Read a portable record without a transfer.", "arrival --json", execute, [mid]
    )
    leaf(
        med,
        "find",
        "List every ID for an exact SHA-256 digest.",
        "--sha256 " + "a" * 64,
        execute,
        [],
        [("--sha256 HASH", "64 lowercase hexadecimal digits.", dict(required=True))],
    )
    leaf(
        med,
        "search",
        "Search the project and authorized remote catalogs by name.",
        "arrival",
        execute,
        [("query", "TEXT", "Case-insensitive part of a name.")],
    )
    leaf(
        med,
        "export",
        "Copy one verified original to ID.ext without transcoding.",
        "arrival --to ./exports --dry-run",
        execute,
        [mid],
        [
            ("--to DIRECTORY", "Destination on this computer.", dict(required=True)),
            dry,
            ("--overwrite", "Replace a regular external export only."),
        ],
    )
    for action, desc in [
        ("collect", "Fetch missing dependencies into the private cache."),
        ("verify", "Check remote copies against their exact digests."),
        ("replicate", "Copy verified objects to another authorized volume."),
    ]:
        dest = (
            [("--to HOST/VOLUME", "Required target volume.", dict(required=True))]
            if action == "replicate"
            else []
        )
        leaf(
            med,
            action,
            desc,
            "--all --dry-run" + (" --to archive/home" if dest else ""),
            execute,
            [],
            [*selection, dry, *dest],
        )
    leaf(
        med,
        "import",
        "Import local, remote or Kling results into managed storage.",
        "take.mp4 --id arrival",
        execute,
        [("file", "[FILE]", "Local input or a path relative to the selected volume or inbox.")],
        [
            ("--id ID", "Logical name. Default derives from the file or task."),
            ("--asset ID", "Add as a candidate without selection or approval."),
            ("--server HOST", "Restrict writes to this SSH host."),
            ("--setup", "Provision --server before import."),
            ("--from-inbox HOST", "Read a relative path under the remote inbox."),
            ("--from-volume HOST/VOLUME", "Read from a registered directory."),
            ("--only-volume HOST/VOLUME", "Restrict import to this destination."),
            ("--prefer-volume HOST/VOLUME", "Try this destination first."),
            (
                "--from-source NAME",
                "Stream an existing Kling result to SSH with remote ffprobe. Otherwise use private temporary storage.",
            ),
            task,
            ("--result N", "One-based result number.", dict(type=int)),
            ("--all-results", "Collect every output of this task."),
            submit,
            dry,
        ],
    )
    name = ("alias", "NAME", "Private source name.")
    leaf(
        source,
        "add",
        "Register a Kling account alias without storing credentials.",
        "studio --provider kling --via app",
        execute,
        [name],
        [
            (
                "--provider NAME",
                "Supported provider is kling.",
                dict(choices=["kling"], default="kling"),
            ),
            (
                "--via MODE",
                "Use the official app CLI or the developer API.",
                dict(choices=["api", "app"], required=True),
            ),
            ("--account NAME", "Private API credential alias.", dict(default="default")),
            ("--route PATH", "Developer task list route.", dict(default="/tasks")),
        ],
    )
    for action, desc in [
        ("show", "Inspect existing task metadata without signed URLs."),
        ("scan", "List accessible tasks or known app IDs."),
        ("sync", "Archive missing project results without new jobs."),
    ]:
        leaf(
            source,
            action,
            desc,
            "studio" + (" --task 123" if action == "show" else "") + " --json",
            execute,
            [name],
            [
                submit,
                task,
                ("--project-only", "Limit to recorded project tasks."),
                ("--missing", "Skip already collected results."),
                ("--page N", "Developer list page starting at one.", dict(type=int, default=1)),
            ],
        )
    leaf(
        commands,
        "migrate",
        "Inventory a 1.1 project offline or migrate to 2.0 with recovery.",
        "--dry-run",
        execute,
        [],
        [
            dry,
            apply,
            (
                "--server HOST",
                "Limit migration to these registered servers. Repeatable.",
                dict(action="append"),
            ),
            ("--resume", "Continue a journaled transfer."),
            ("--rollback", "Restore pre-migration project documents."),
        ],
    )


def manage(reg, args):
    op = args.operation
    if op == "server setup":
        return reg.setup(args.host, args.user, args.port)
    if op == "server list":
        return list(reg.servers)
    if op == "volume add":
        if args.reserve_bytes < 0:
            raise ProjectError("Invalid reserve.")
        return reg.add(
            args.host,
            args.alias,
            args.root,
            mount=args.mount,
            read_only=args.read_only,
            reserve_bytes=args.reserve_bytes,
        )
    if op == "volume list":
        return reg.server(args.host)["volumes"]
    if op == "volume scan":
        if args.apply and args.dry_run:
            raise ProjectError("Choose --apply or --dry-run.")
        data = call(*reg.split(args.volume), "scan")
        if args.apply:
            reg.data.setdefault("media_index", {})[args.volume] = data
            reg.save()
        return data
    if op in ("server doctor", "volume doctor", "server status"):
        keys = reg.targets()
        if op == "server doctor":
            reg.server(args.host)
            keys = [k for k in keys if k.startswith(args.host + "/")]
        if op == "volume doctor":
            keys = [args.volume]
        if not keys:
            reg.require()
        status = reg.status(keys)
        if op.endswith("doctor") and any("error" in row for row in status.values()):
            raise ProjectError(str(status))
        return status
    if op.startswith("server"):
        reg.server(args.host)
        hosts = list(reg.policy.get("attached", reg.servers))
        if op == "server detach":
            hosts = [s for s in hosts if s != args.host]
        elif args.host not in hosts:
            hosts.append(args.host)
        reg.policy["attached"] = hosts
        if op == "server prefer":
            for key, write in [("media_search_order", False), ("media_write_order", True)]:
                reg.policy[key] = sorted(
                    reg.targets(write), key=lambda k: not k.startswith(args.host + "/")
                )
        reg.require()
        reg.save()
    if op == "media placement set":
        if set(args.targets) - set(reg.targets(True)) or len(set(args.targets)) != len(
            args.targets
        ):
            raise ProjectError("Choose distinct authorized writable volumes.")
        reg.policy["media_write_order"] = args.targets
        reg.save()
    return dict(read=reg.targets(), write=reg.targets(True))


def ingest(project, reg, args, path, name, mid=None, *, stored=None):
    if not path and not stored:
        raise ProjectError("Provide an input file.")
    rec = stored[0] if stored else describe(path, name)
    mid = check_name(
        mid
        or args.id
        or re.sub("[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-")
        or "media-" + rec["sha256"][:12]
    )
    if args.only_volume and args.server and not args.only_volume.startswith(args.server + "/"):
        raise ProjectError("Incompatible targets.")
    options = dict(only=args.only_volume or args.server, prefer=args.prefer_volume)
    with locked(project):
        catalog = Catalog(project)
        old = project.dictionary.get(mid)
        if old and old["sha256"] != rec["sha256"]:
            raise ProjectError("Media ID already bound to different content.")
        if args.asset:
            catalog.get_asset(args.asset)
        if args.dry_run:
            return dict(id=mid, status="dry_run", **rec)
        if args.setup and not stored:
            if not args.server:
                raise ProjectError("--setup needs --server.")
            reg.setup(args.server)
        if args.asset:
            if old:
                for candidate in catalog.candidates.values():
                    if candidate.asset == args.asset and candidate.record.value.get("media") == mid:
                        return dict(id=mid, candidate=candidate.id, status="existing")
            candidate = (
                catalog.add_stored(args.asset, mid, rec, stored[1])
                if stored
                else catalog.add(args.asset, path, media_id=mid, placement=options)
            )
            return dict(id=mid, candidate=candidate, status="imported")
        key = stored[2] if stored else reg.send(path, rec, **options)
        if not old or "properties" not in old and rec["kind"] != "file":
            project.dictionary[mid] = rec
            catalog._save()
        return dict(id=mid, volume=key, status="verified", **rec)


def needed(project, args):
    if args.all:
        if args.cut or args.scene:
            raise ProjectError("Choose --all or a cut selection.")
        return sorted(project.dictionary)
    from ..screenplay import read_screenplay
    from ..timeline import _expand

    project.metadata_only = True
    catalog = Catalog(project)
    script = read_screenplay(project)
    found = set()

    def visit(row):
        if isinstance(row, list):
            for item in row:
                visit(item)
        elif isinstance(row, dict):
            for key, val in row.items():
                if (
                    key in ("file", "media", "source")
                    and isinstance(val, str)
                    and val in project.dictionary
                ):
                    found.add(val)
                elif key == "asset" and isinstance(val, str):
                    asset = catalog.get_asset(val)
                    cid = (
                        row.get("candidate")
                        or row.get("preview_candidate")
                        or asset.value.get("approval", {}).get("candidate")
                    )
                    if cid:
                        if cid not in catalog.candidates:
                            raise ProjectError("Invalid candidate.")
                        found.add(catalog.candidates[cid].record.value["media"])
                else:
                    visit(val)

    from ..direction import Bible
    from ..generation.references import story

    bible = Bible(script, catalog)
    matched = False
    for shot in _expand(project):
        if not args.scene or shot.scene == args.scene:
            matched = True
            visit(shot.source.value)
            visit(script.scenes[shot.scene].value)
            for ref in story(catalog, "shot", shot.source, ancestors=True):
                if "media" in ref:
                    found.add(ref["media"])
            direction = bible.for_shot(shot)
            visit(direction.states)
            visit(direction.styles)
    if args.scene and not matched:
        raise ProjectError("Scene is not present in the cut.")
    for row in (project.layout, project.finish):
        if row:
            visit(row.value)
    return sorted(found)


def operations(project, reg, args):
    op = args.operation
    if op == "migrate":
        from .migration import migrate

        with locked(project):
            return migrate(project, reg, args)
    if not project.portable:
        raise ProjectError("Run cineyml migrate --dry-run first.")
    if op.startswith("media source") or getattr(args, "from_source", None):
        from .provider import collect

        return collect(project, reg, args)
    if op == "media publish":
        from ..project.data import Field
        from ..project.paths import resolve

        path = resolve(project.root, Field(args.file, "Output"))
        if (
            path != project.root / args.file
            or path == project.output
            or not path.is_relative_to(project.output)
            or not path.exists()
        ):
            raise ProjectError("Choose an existing output within storage.output_dir.")
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        items = {}
        for p in files:
            if p.resolve() != p or p.is_symlink():
                raise ProjectError("Refusing to publish links.")
            if p.is_dir():
                continue
            if not p.is_file():
                raise ProjectError("Refusing a special file.")
            rel = p.relative_to(project.root).as_posix()
            items[rel] = dict(size_bytes=p.stat().st_size)
            if not args.dry_run:
                data = describe(p)
                reg.send(p, data, only=args.only_volume)
                items[rel] = data
        return dict(outputs=items, dry_run=args.dry_run)
    if op == "media import":
        if not args.file or args.from_volume and args.from_inbox:
            raise ProjectError("Supply one input.")
        if args.from_volume or args.from_inbox:
            key = args.from_volume or args.from_inbox + "/home"
            if key not in reg.targets():
                raise ProjectError("Volume is not attached.")
            rel = args.file if args.from_volume else "inbox/" + args.file
            if args.dry_run:
                return dict(status="dry_run", source=key)
            with TemporaryDirectory(dir=scratch(project)) as folder:
                path = Path(folder) / "input"
                with path.open("wb") as stream:
                    call(*reg.split(key), "read", dest=stream, path=rel)
                return ingest(project, reg, args, path, Path(args.file).name)
        return ingest(project, reg, args, Path(args.file), Path(args.file).name)
    Catalog(project)
    if op == "media show":
        return dict(id=args.id, **record(project, args.id))
    if op == "media export":
        return export(project, args.id, args.to, dry_run=args.dry_run, overwrite=args.overwrite)
    if op == "media find":
        if not re.fullmatch("[a-f0-9]{64}", args.sha256):
            raise ProjectError("Invalid SHA-256 digest.")
        return dict(
            ids=sorted(k for k, v in project.dictionary.items() if v["sha256"] == args.sha256)
        )
    if op == "media search":
        query = args.query.casefold()
        ids = sorted(
            k
            for k, v in project.dictionary.items()
            if query in (k + " " + v.get("name", "")).casefold()
        )
        files = {}
        unavailable = []
        for key in reg.targets():
            try:
                files[key] = [
                    r
                    for r in call(*reg.split(key), "scan")["entries"]
                    if query in r["name"].casefold()
                ]
            except ProjectError:
                unavailable.append(key)
        return dict(ids=ids, files=files, unavailable=unavailable)
    ids = needed(project, args)
    project.metadata_only = False
    selected = {mid: (project, mid) for mid in ids}
    if args.all:
        from ..editions import approved

        for path in sorted((project.root / "approvals").glob("*.json")):
            frozen = approved(str(project.root), path.stem, metadata_only=True)
            Catalog(frozen)
            frozen.metadata_only = False
            for mid, row in frozen.dictionary.items():
                if project.dictionary.get(mid, {}).get("sha256") != row["sha256"]:
                    selected[f"approval/{path.stem}/{mid}"] = frozen, mid
    result = {}
    if not args.dry_run:
        for mid, (view, name) in selected.items():
            row = record(view, name)
            if op == "media verify":
                copies = []
                for key in reg.targets():
                    try:
                        if (
                            call(*reg.split(key), "verify", sha256=row["sha256"])["sha256"]
                            == row["sha256"]
                        ):
                            copies.append(key)
                    except ProjectError:
                        continue
                if not copies:
                    raise ProjectError(f"No verified replica of {mid}.")
                result[mid] = copies
            else:
                path = cached(view, name)
                result[mid] = (
                    reg.send(path, row, only=args.to) if op == "media replicate" else "verified"
                )
    return dict(ids=sorted(selected), results=result, dry_run=args.dry_run)


def execute(args):
    op = args.operation
    private = op.startswith("volume ") or op in ("server list", "server setup", "server doctor")
    project = None if private else open_project(args.project, getattr(args, "cut", None))
    reg = Registry(project)
    if op.startswith(("volume ", "server ", "media placement")):
        return emit(args, manage(reg, args))
    return emit(args, operations(project, reg, args))
