"""Portable, versioned source archives. Never extract paths supplied by zipfile."""

import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from ..assets import Catalog
from ..commands import emit, group, leaf
from ..cut import arrange
from ..editions import _digest, approved
from ..generation.ledger import Ledger, locked
from ..generation.model import Production
from ..media import fingerprint
from ..project import git
from ..project.data import ProjectError, sync_directory
from ..project.loader import open_project
from ..sources import resolve_clips
from .connection import Registry
from .objects import cached, restoring

FORMAT = "cineyml-source-v1"
INDEX = "inventory.json"


def register(commands):
    root = group(
        commands, "package", "Move the complete source project between independent SSH libraries."
    )
    archive = ("archive", "ARCHIVE", "ZIP64 archive on this workstation.")
    dry = ("--dry-run", "List the planned transfer without publishing files or contacting storage.")
    leaf(
        root,
        "create",
        "Archive all source variants, project documents and approvals. Exclude outputs, credentials and caches.",
        "../film.cineyml.zip --dry-run",
        execute,
        [archive],
        [dry],
    )
    leaf(
        root,
        "inspect",
        "Read the inventory locally. Use --verify to check every byte.",
        "film.cineyml.zip --verify",
        execute,
        [archive],
        [("--verify", "Read and hash all entries without extraction.")],
    )
    leaf(
        root,
        "import",
        "Verify and restore to a new directory and your own registered media library.",
        "film.cineyml.zip --to restored",
        execute,
        [archive],
        [
            (
                "--to DIRECTORY",
                "New project folder. Existing destinations are refused.",
                dict(required=True),
            ),
            ("--only-volume HOST/VOLUME", "Restrict new writes to one volume."),
            dry,
        ],
    )


def safe(name):
    parts = PurePosixPath(name).parts
    if (
        not parts
        or PurePosixPath(name).is_absolute()
        or str(PurePosixPath(name)) != name
        or "\\" in name
        or ":" in name
        or any(ord(c) < 32 for c in name)
    ):
        raise ProjectError("Unsafe archive member name.")
    for part in parts:
        if (
            part in ("..", ".")
            or part.startswith(".")
            and part != ".gitignore"
            or part.lower().endswith((".key", ".pem", ".p12", ".log", ".tmp"))
            or part.lower().startswith(("credentials.", "secrets."))
        ):
            raise ProjectError("Private or unsafe source path.")
    return name


def snapshot(project, *, full):
    root = project.root
    if not project.portable:
        raise ProjectError("Migrate to format 2.0 before packaging.")
    docs = {Path("cineyml.yml"), Path(".gitignore")}
    objects = {}
    variants = {}

    def add(p, scope):
        Catalog(p)
        variants[scope] = {mid: rec["sha256"] for mid, rec in p.dictionary.items()}
        for name, rec in p.dictionary.items():
            sha = rec["sha256"]
            if sha in objects and objects[sha][0]["size_bytes"] != rec["size_bytes"]:
                raise ProjectError("Conflicting object sizes.")
            objects[sha] = (rec, p, name)

    for key in ["main", *project.manifest.value.get("cuts", {})]:
        p = open_project(str(root), key)
        if full:
            clips, notes, _ = resolve_clips(p, "validate", full=True)
            arrange(p, clips, notes)
            Production(p).validate()
        else:
            from ..generation.references import bible_entries
            from ..timeline import _expand

            p.document(p.file("screenplay"))
            list(_expand(p))
            bible_entries(p)
            if "generation" in p.manifest.value["files"]:
                p.metadata_only = True
                Production(p)
        add(p, "cut/" + key)
        docs.update(p.metadata)
    ledger = Ledger(project)
    for run in ledger.all():
        docs.add(ledger.path(run["id"]).relative_to(root))
    for path in sorted((root / "approvals").glob("*.json")):
        docs.add(path.relative_to(root))
        if full:
            p = approved(str(root), path.stem)
        else:
            frozen = json.loads(path.read_bytes())
            if frozen.pop("digest") != _digest(frozen):
                raise ProjectError("Invalid approval digest.")
            p = open_project(str(root), path.stem, frozen=frozen)
        add(p, "approval/" + path.stem)
    # Include source notes, even outside the project manifest. Never sweep private or ignored data.
    if (root / ".git").is_dir():
        names = git.git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        for raw in names.split(b"\0"):
            rel = Path(os.fsdecode(raw))
            if (
                rel.suffix.lower() in (".csd", ".orc", ".sco", ".md", ".txt", ".srt", ".vtt")
                and (root / rel).is_file()
                and not any(
                    part.startswith(".") or part.lower() in ("secrets", "credentials")
                    for part in rel.parts
                )
                and not (root / rel).is_relative_to(project.output)
            ):
                docs.add(rel)
    entries = {}
    for rel in sorted(docs):
        path = root / rel
        if path.resolve() != path or not path.is_file() or path.is_relative_to(project.output):
            raise ProjectError(f"Missing, linked or excluded source {rel}.")
        name = "project/" + safe(rel.as_posix())
        size, sha = fingerprint(path)
        entries[name] = dict(sha256=sha, size_bytes=size)
    for sha, (rec, _, _) in sorted(objects.items()):
        entries["objects/" + sha] = dict(sha256=sha, size_bytes=rec["size_bytes"])
    return dict(
        format=FORMAT,
        project=project.manifest.value["project"]["id"],
        variants=variants,
        files=entries,
    ), objects


def transfer(src, rec, dest=None):
    total = 0
    digest = hashlib.sha256()
    while data := src.read(1024 * 1024):
        total += len(data)
        if total > rec["size_bytes"]:
            raise ProjectError("Archive entry is too large.")
        digest.update(data)
        if dest:
            dest.write(data)
    if total != rec["size_bytes"] or digest.hexdigest() != rec["sha256"]:
        raise ProjectError("Archive entry failed size or SHA-256 verification.")


def create(project, path, dry):
    if os.path.lexists(path) or path.resolve() != path or path.is_relative_to(project.root):
        raise ProjectError("Choose a new archive outside the film folder without symbolic links.")
    manifest, objects = snapshot(project, full=not dry)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent) as tmp:
            with ZipFile(tmp, "w", compression=ZIP_STORED, allowZip64=True) as archive:
                archive.writestr(
                    INDEX, json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
                )
                for name, rec in manifest["files"].items():
                    group, key = name.split("/", 1)
                    if group == "objects":
                        _, source, mid = objects[key]
                        origin = cached(source, mid)
                    else:
                        origin = project.root / key
                    with origin.open("rb") as inp, archive.open(name, "w", force_zip64=True) as out:
                        transfer(inp, rec, out)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
            sync_directory(path.parent)
    return dict(archive=str(path), dry_run=dry, **manifest)


def inspect(archive):
    names = set()
    for entry in archive.infolist():
        name = safe(entry.filename)
        if (
            entry.orig_filename != name
            or name.casefold() in names
            or entry.is_dir()
            or entry.flag_bits & 1
            or entry.compress_type != ZIP_STORED
            or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
        ):
            raise ProjectError("Duplicate or unsupported archive member.")
        names.add(name.casefold())
    if archive.getinfo(INDEX).file_size > 64 * 1024 * 1024:
        raise ProjectError("Oversized source inventory.")

    def unique(items):
        data = dict(items)
        if len(data) != len(items):
            raise ProjectError("Duplicate inventory field.")
        return data

    manifest = json.loads(archive.read(INDEX), object_pairs_hook=unique)
    entries = manifest["files"]
    if (
        manifest["format"] != FORMAT
        or set(archive.namelist()) != {INDEX, *entries}
        or "project/cineyml.yml" not in entries
    ):
        raise ProjectError("Incomplete or unsupported source inventory.")
    for name, rec in entries.items():
        if (
            not re.fullmatch("[a-f0-9]{64}", rec["sha256"])
            or type(rec["size_bytes"]) is not int
            or rec["size_bytes"] != archive.getinfo(name).file_size
        ):
            raise ProjectError("Invalid source identity.")
        if not name.startswith("project/") and name != "objects/" + rec["sha256"]:
            raise ProjectError("Unexpected archive member.")
        if name.startswith("project/") and rec["size_bytes"] > 128 * 1024 * 1024:
            raise ProjectError("Oversized project document.")
    return manifest


def restore(archive, manifest, folder, only):
    if os.path.lexists(folder) or folder.resolve() != folder:
        raise ProjectError("Choose a new destination without links.")
    Registry().require()
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "project"
        stage.mkdir()
        git.initialize(stage)
        for name, rec in manifest["files"].items():
            target = Path(tmp) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with (
                archive.open(name) as src,
                target.open("wb" if name == "project/.gitignore" else "xb") as out,
            ):
                transfer(src, rec, out)
        project = open_project(str(stage))
        registry = Registry(project)
        registry.require()
        if not project.portable or project.manifest.value["project"]["id"] != manifest["project"]:
            raise ProjectError("Mismatched project identity.")
        expected, objects = snapshot(project, full=False)
        if expected["variants"] != manifest["variants"] or {
            "objects/" + sha for sha in objects
        } != {k for k in manifest["files"] if k.startswith("objects/")}:
            raise ProjectError("Archive is missing a source or has undeclared objects.")
        project.media.mkdir(parents=True, mode=0o700, exist_ok=True)
        for sha, (rec, source, mid) in objects.items():
            original = Path(tmp) / "objects" / sha
            if original.stat().st_size != rec["size_bytes"]:
                raise ProjectError("Invalid object size in project.")
            target = cached(source, mid, fetch=False)
            os.link(original, target)
        project.output.mkdir(parents=True, exist_ok=True)
        checked, _ = snapshot(project, full=True)
        if checked != manifest:
            raise ProjectError("Source inventory does not match the project.")
        project.check_git()
        for sha, (rec, _, _) in objects.items():
            registry.send(Path(tmp) / "objects" / sha, rec, only=only)
        if os.path.lexists(folder):
            raise ProjectError("Destination is now in use.")
        stage.rename(folder)
        sync_directory(folder.parent)


def execute(args):
    path = Path(os.path.abspath(Path(args.archive).expanduser()))
    try:
        if args.operation == "package create":
            project = open_project(args.project)
            with locked(project):
                return emit(args, create(project, path, args.dry_run))
        with ZipFile(path) as archive:
            data = inspect(archive)
            if args.operation == "package inspect":
                if args.verify:
                    for name, rec in data["files"].items():
                        with archive.open(name) as stream:
                            transfer(stream, rec)
                return emit(args, dict(verified=args.verify, **data))
            folder = Path(os.path.abspath(Path(args.to).expanduser()))
            if not args.dry_run:
                with restoring.set(True):
                    restore(archive, data, folder, args.only_volume)
            return emit(args, dict(destination=str(folder), dry_run=args.dry_run, **data))
    except ProjectError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        BadZipFile,
        EOFError,
        UnicodeError,
        RecursionError,
    ) as exc:
        raise ProjectError("Invalid or corrupt source package.") from exc
