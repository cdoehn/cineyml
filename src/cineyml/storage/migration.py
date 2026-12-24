"""Non-destructive, resumable import of format 1.1 and immutable cut snapshots."""

import base64
import json
import os
import re
from tempfile import NamedTemporaryFile

from ..cut import arrange
from ..edit import _document, _dump
from ..editions import _digest
from ..media import fingerprint
from ..project.data import Field, ProjectError, load_yaml, sync_directory, write_yaml
from ..project.loader import open_project
from ..project.paths import resolve
from ..sources import resolve_clips
from .connection import call
from .objects import cached, describe


def _safe(root, rel):
    path = resolve(root, Field(rel, "Migration"))
    if path != root / rel or not path.is_file() or path.stat().st_nlink != 1:
        raise ProjectError(f"Expected a unique project file for {rel}.")
    return path


def _save(path, info):
    # Literal snapshots include significant whitespace and line endings.
    saved = dict(info)
    for k in ("old", "new"):
        saved[k] = {
            name: base64.b64encode(text.encode()).decode() for name, text in info[k].items()
        }
    write_yaml(path, saved)


def _load(path):
    try:
        info = load_yaml(path, "Migration journal").value
        for k in ("old", "new"):
            info[k] = {
                name: base64.b64decode(raw, validate=True).decode() for name, raw in info[k].items()
            }
        if set(info["old"]) != set(info["new"]):
            raise ValueError
        return info
    except (AttributeError, KeyError, ValueError, TypeError) as exc:
        raise ProjectError("Invalid migration journal.") from exc


def _activate(root, old, new):
    for rel in old:
        if _safe(root, rel).read_bytes() not in (old[rel].encode(), new[rel].encode()):
            raise ProjectError(f"{rel} changed since inventory. Resolve differences first.")
    for rel in sorted(new, key=lambda name: name == "cineyml.yml"):
        path = _safe(root, rel)
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(new[rel].encode())
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp.name, path.stat().st_mode & 0o777)
        os.replace(tmp.name, path)
        sync_directory(path.parent)


class Inventory:
    def __init__(self, project):
        self.project = project
        self.root = project.root
        self.paths = {}
        self.records = {}
        self.old = {}
        self.new = {}
        self.unknown = []

    def add(self, rel, digest=None):
        path = resolve(self.root, Field(rel, "Migration"))
        if (
            not path.is_file()
            or path != self.root / rel
            or ".git" in path.parts
            or ".cineyml" in path.relative_to(self.root).parts
        ):
            raise ProjectError(f"Missing or linked migration source {rel}.")
        if rel not in self.paths:
            row = describe(path)
            name = re.sub("[^A-Za-z0-9_-]+", "-", path.stem).strip("-_")[:64] or "item"
            mid = f"m-{name}-{row['sha256'][:12]}"
            i = 1
            base = mid
            while mid in self.records:
                i += 1
                mid = f"{base}-{i}"
            self.records[mid] = row
            self.paths[rel] = mid
        mid = self.paths[rel]
        if digest and digest != self.records[mid]["sha256"]:
            raise ProjectError(f"Historical checksum mismatch for {rel}.")
        return mid

    def convert(self, data):
        if isinstance(data, list):
            for item in data:
                self.convert(item)
        if not isinstance(data, dict):
            return
        for key, value in list(data.items()):
            if (
                key in ("source", "file", "path", "font")
                and isinstance(value, str)
                and (key != "path" or "sha256" in data)
                and (not value.endswith((".yml", ".yaml")) or data.get("kind") == "file")
            ):
                if key == "source":
                    data[key] = {"media": self.add(value)}
                elif key == "font":
                    data[key] = self.add(value)
                else:
                    data["media"] = self.add(value, data.get("sha256"))
                    del data[key]
            else:
                self.convert(value)

    def convert_docs(self, docs):
        master = docs["cineyml.yml"]
        master["cineyml_version"] = "2.0"
        master["storage"].pop("media_dir", None)
        for key, data in docs.items():
            if key != "cineyml.yml":
                self.convert(data)
        docs[master["files"]["assets"]]["media"] = dict(self.records)

    def read(self):
        names = {"cineyml.yml"}
        for cut_id in ["main", *self.project.manifest.value.get("cuts", {})]:
            p = open_project(str(self.root), cut_id)
            from ..generation.ledger import Ledger
            from ..generation.model import Production
            from ..screenplay import read_screenplay
            from ..timeline import _expand

            read_screenplay(p)
            list(_expand(p))
            p.document(p.file("assets"))
            Production(p)
            if "bible" in p.manifest.value["files"]:
                doc = p.document(p.file("bible"))
                for item in doc.value.get("entries", []):
                    if isinstance(item, str):
                        p.document(Field(item, "Bible"))
            names.update(p.inputs)
            ledger = Ledger(p)
            for run in ledger.all():
                names.add(str(ledger.path(run["id"]).relative_to(self.root)))
        docs = {}
        for name in sorted(names):
            self.old[name] = _safe(self.root, name).read_bytes().decode()
            docs[name] = _document(self.old[name], name)
        self.convert_docs(docs)
        for folder in (self.project.media,):
            for path in sorted(folder.rglob("*")):
                if path.is_symlink():
                    raise ProjectError("Resolve links before migration.")
                if (
                    path.is_file()
                    and not path.name.startswith(".")
                    and (
                        folder == self.project.media
                        or path.suffix not in (".json", ".html", ".log")
                    )
                ):
                    rel = str(path.relative_to(self.root))
                    if rel not in self.paths:
                        self.unknown.append(rel)
                        self.add(rel)
        for path in sorted((self.root / "approvals").glob("*.json")):
            name = str(path.relative_to(self.root))
            self.old[name] = _safe(self.root, name).read_bytes().decode()
            frozen = json.loads(self.old[name])
            if (
                frozen.pop("digest") != _digest(frozen)
                or frozen["project"] != self.project.manifest.value["project"]["id"]
            ):
                raise ProjectError("Invalid approval before migration.")
            original = {k: _document(v, k) for k, v in frozen["documents"].items()}
            self.convert_docs(original)
            frozen["documents"] = {k: _dump(v) for k, v in original.items()}
            frozen["media"] = {self.add(k, v): v for k, v in frozen["media"].items()}

            def portable(obj):
                if isinstance(obj, dict):
                    return {self.paths.get(k, k): portable(v) for k, v in obj.items()}
                if isinstance(obj, list):
                    return [portable(x) for x in obj]
                return self.paths.get(obj, obj) if isinstance(obj, str) else obj

            frozen["render"] = portable(frozen["render"])
            frozen["digest"] = _digest(frozen)
            self.new[name] = json.dumps(frozen, ensure_ascii=False, indent=2) + "\n"
        docs[self.project.file("assets").text()]["media"] = dict(self.records)
        # Keep previous outputs in the transfer journal only. An explicit source
        # reference to an output was already collected by convert_docs.
        for path in sorted(self.project.output.rglob("*")):
            if path.is_symlink():
                raise ProjectError("Resolve output links before migration.")
            if (
                path.is_file()
                and not path.name.startswith(".")
                and path.suffix not in (".json", ".html", ".log")
            ):
                rel = str(path.relative_to(self.root))
                if rel not in self.paths:
                    self.unknown.append(rel)
                    self.add(rel)
        for name, data in docs.items():
            self.new[name] = _dump(data)


def _check(project, new):
    from ..editions import positions

    proposed = {project.root / name: text for name, text in new.items()}
    for key in ["main", *project.manifest.value.get("cuts", {})]:

        def layout(p):
            clips, notes, _ = resolve_clips(p, "validate", full=True)
            cut = arrange(p, clips, notes)
            return cut.frames, cut.samples, positions(cut), [c.picture.sha256 for c in clips]

        before = layout(open_project(str(project.root), key))
        after = layout(open_project(str(project.root), key, proposed=proposed))
        if before != after:
            raise ProjectError(f"Migration would change the cut {key}.")
    for name, text in new.items():
        if name.startswith("approvals/"):
            frozen = json.loads(text)
            p = open_project(str(project.root), frozen["cut"], frozen=frozen)
            layout(p)
            for mid, digest in frozen["media"].items():
                if fingerprint(cached(p, mid))[1] != digest:
                    raise ProjectError("Approval content changed.")


def migrate(project, reg, args):
    if sum([args.dry_run, args.apply, args.resume, args.rollback]) != 1:
        raise ProjectError("Choose exactly one of --dry-run, --apply, --resume or --rollback.")
    root = project.root
    journal = resolve(root, Field(".cineyml/migration.yml", "Migration"))
    if journal != root / ".cineyml/migration.yml":
        raise ProjectError("Invalid private migration directory.")
    if args.resume or args.rollback:
        info = _load(journal)
        if args.rollback:
            _activate(root, info["new"], info["old"])
            info["state"] = "rolled_back"
            _save(journal, info)
            return dict(status="rolled_back")
        if info["state"] == "complete":
            return dict(status="complete")
        if info["state"] == "activating":
            _activate(root, info["old"], info["new"])
            info["state"] = "complete"
            _save(journal, info)
            return dict(status="complete")
    else:
        if project.portable:
            raise ProjectError("Already using format 2.0.")
        inv = Inventory(project)
        inv.read()
        unique = {r["sha256"]: r["size_bytes"] for r in inv.records.values()}
        summary = dict(
            files=inv.paths,
            unregistered=inv.unknown,
            unique_bytes=sum(unique.values()),
            duplicates=len(inv.paths) - len(unique),
            servers=args.server or reg.targets(True),
        )
        if args.dry_run:
            return dict(status="dry_run", **summary)
        if journal.exists() and load_yaml(journal, "Journal").value.get("state") != "rolled_back":
            raise ProjectError("Migration journal exists. Use --resume or --rollback.")
        info = dict(
            state="transferring",
            old=inv.old,
            new=inv.new,
            records=inv.records,
            confirmed={},
            **summary,
        )
    reg.require()
    journal.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    _save(journal, info)
    for rel, mid in info["files"].items():
        path = resolve(root, Field(rel, "Migration"))
        rec = info["records"][mid]
        if fingerprint(path) != (rec["size_bytes"], rec["sha256"]):
            raise ProjectError(f"Changed input {rel}.")
        for host in info["servers"]:
            try:
                key = info["confirmed"].get(mid)
                if key and key in reg.targets():
                    call(*reg.split(key), "verify", sha256=rec["sha256"])
                else:
                    key = reg.send(path, rec, only=host)
                info["confirmed"][mid] = key
                _save(journal, info)
                break
            except ProjectError:
                info["confirmed"].pop(mid, None)
                if host == info["servers"][-1]:
                    raise
    _check(project, info["new"])
    info["state"] = "activating"
    _save(journal, info)
    _activate(root, info["old"], info["new"])
    info["state"] = "complete"
    _save(journal, info)
    return dict(status="complete", count=len(info["files"]), unique_bytes=info["unique_bytes"])
