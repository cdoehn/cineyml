"""Portable film subjects and private, versioned provider bindings."""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from .assets import Catalog
from .generation.references import bible_entries, links
from .project.data import ProjectError, load_yaml, write_yaml


def provider_adapters():
    from .generation import kling_subjects

    return {"kling": kling_subjects}


def provider(name):
    try:
        return provider_adapters()[name]
    except KeyError:
        raise ProjectError("This adapter does not support subject resolution.") from None


def scope_for(provider, via, account):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", account):
        raise ProjectError("Use a lowercase account alias starting with a letter.")
    return Scope(provider, via, account)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Subject:
    entry: str
    state: str | None
    kind: str
    description: str
    references: list
    fingerprint: str

    def sources(self, kind):
        unique = {}
        for ref in self.references:
            if ref["kind"] == kind:
                unique.setdefault(ref["sha256"], ref["media"])
        return list(unique.values())


class Library:
    def __init__(self, project):
        self.project = project
        if not project.portable:
            raise ProjectError("Use format 2.0 for subjects. Start with cineyml migrate --dry-run.")
        self.entries = bible_entries(project)
        self.catalog = Catalog(project)

    def get(self, name, state=None):
        if name not in self.entries:
            raise ProjectError(f"Unknown subject {name}.")
        item = self.entries[name]
        owners = [item]
        if state is not None:
            if state not in item.value.get("states", {}):
                raise ProjectError(f"Unknown state {state} for {name}.")
            owners.append(item["states"][state])
        kind = item["kind"].text()
        refs = []
        for owner in owners:
            refs.extend(links(self.catalog, owner, bible=True))
        from .direction import DETAILS

        desc = " ".join(
            ("" if key == "description" else title + ": ") + o[key].text()
            for o in owners
            for key, title in DETAILS.items()
            if key in o.value
        )
        fp = digest(
            [
                kind,
                [
                    {k: v for k, v in o.value.items() if k not in ("states", "references")}
                    for o in owners
                ],
                refs,
            ]
        )
        return Subject(name, state, kind, desc, refs, fp)

    def select(self, prompt):
        if "subjects" not in prompt.value:
            return []
        if prompt.value["type"] not in ("video", "image"):
            prompt.fail("Only image and video prompts accept subjects.")
        seen = set()
        selected = []
        for row in prompt["subjects"].items():
            data = row.fields(("entry",), ("state",))
            key = row["entry"].text(), row["state"].text() if "state" in data else None
            if key in seen:
                row.fail("Duplicate subject and state.")
            seen.add(key)
            selected.append(self.get(*key))
        return selected

    def choose(self, entry, state, prompt, model):
        if prompt:
            if entry or state:
                raise ProjectError("Choose one entry or --prompt.")
            return self.select(model.entry("prompt", prompt))
        if entry:
            return [self.get(entry, state)]
        if state:
            raise ProjectError("--state requires an entry.")
        return [
            self.get(name, s)
            for name, item in self.entries.items()
            for s in (None, *item.value.get("states", {}))
        ]


@dataclass(frozen=True)
class Scope:
    provider: str
    via: str
    account: str


class Bindings:
    """A portable project ID shares a local history across its checkouts, never across accounts."""

    def __init__(self, project, scope):
        self.scope = scope
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        folder = base / "cineyml" / "subjects"
        if (
            not base.is_absolute()
            or folder.resolve() != folder
            or folder.is_relative_to(project.root)
        ):
            raise ProjectError(
                "Keep the private subject registry outside the film in an unlinked XDG directory."
            )
        self.project_id = project.manifest.value["project"]["id"]
        self.path = folder / (digest(self.project_id) + ".yml")
        self.read()

    def read(self):
        path = self.path
        if (
            path.is_symlink()
            or path.exists()
            and (
                not path.is_file()
                or path.stat().st_nlink != 1
                or path.stat().st_mode & 0o077
                or path.stat().st_uid != os.getuid()
            )
        ):
            raise ProjectError("Refusing an unsafe private subject registry.")
        self.records = []
        if path.exists():
            data = load_yaml(path, "Private subject registry").value
            if (
                not isinstance(data, dict)
                or data.get("project") != self.project_id
                or not isinstance(data.get("records"), list)
                or not all(self._valid(r) for r in data["records"])
            ):
                raise ProjectError("Invalid private subject registry.")
            self.records = data["records"]

    @staticmethod
    def _valid(row):
        if not isinstance(row, dict) or row.get("status") not in (
            "bound",
            "pending",
            "uncertain",
            "failed",
        ):
            return False
        fields = [
            "entry",
            "fingerprint",
            "provider",
            "account",
            "via",
            "external_name",
            "external_type",
        ]
        if row["status"] == "bound":
            fields.append("external_id")
        if row["status"] == "pending":
            fields.append("task")
        return (
            all(isinstance(row.get(k), str) and row[k] for k in fields)
            and (row.get("state") is None or isinstance(row["state"], str))
            and bool(re.fullmatch("[0-9a-f]{64}", row["fingerprint"]))
        )

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ProjectError("Another subject sync is running.") from exc
            self.read()
            yield
        finally:
            os.close(fd)

    def save(self):
        write_yaml(self.path, dict(project=self.project_id, records=self.records))

    def key(self, sub):
        return dict(**asdict(self.scope), entry=sub.entry, state=sub.state)

    def history(self, sub):
        key = self.key(sub)
        return [r for r in self.records if all(r.get(k) == v for k, v in key.items())]

    def current(self, sub):
        return next(
            (r for r in reversed(self.history(sub)) if r["fingerprint"] == sub.fingerprint), None
        )

    def status(self, sub):
        history = self.history(sub)
        row = self.current(sub)
        return dict(
            **self.key(sub),
            kind=sub.kind,
            fingerprint=sub.fingerprint,
            status=row["status"] if row else "changed" if history else "missing",
            versions=len(history),
            binding=row,
        )

    def record(self, sub, **data):
        row = dict(**self.key(sub), fingerprint=sub.fingerprint, **data)
        self.records.append(row)
        self.save()
        return row
