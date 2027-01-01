"""Lokale Kandidaten mit unveränderlichen Nachweisen und getrennten Entscheidungen."""

import getpass
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .media import Media, fingerprint, probe
from .project.data import Field, ProjectError, load_yaml, sync_directory, write_yaml
from .project.loader import Project
from .project.paths import resolve

FOLDERS = {
    "image": "images",
    "video": "videos",
    "speech": "speech",
    "sound": "sounds",
    "music": "music",
}
DECISIONS = {"selection": "selected_at", "approval": "approved_at"}


def _timestamp(field: Field):
    try:
        if datetime.fromisoformat(field.text()).tzinfo is None:
            raise ValueError
    except ValueError:
        field.fail("Expected a timestamp with a time zone.")


def _actor():
    config = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "cineyml/config.yml"
    )
    if config.is_file():
        doc = load_yaml(config, "User configuration")
        if not isinstance(doc.value, dict):
            doc.fail("Expected a mapping.")
        if "actor" in doc.value:
            return doc["actor"].text()
    return getpass.getuser()


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _identity(path: Path):
    info = path.stat()
    return info.st_dev, info.st_ino


@dataclass(frozen=True)
class Candidate:
    asset: str
    kind: str
    record: Field
    path: Path
    project: Project | None = None

    @property
    def id(self):
        return self.record["id"].text()

    def fail(self, reason):
        ref = self.record["media" if "media" in self.record.value else "path"]
        ref.fail(f"Asset {self.asset}, candidate {self.id}, “{ref.value}” — {reason}")

    def verify(self, *, full=True) -> Media:
        if self.project and self.project.portable:
            if self.project.metadata_only:
                from .storage.objects import details

                info = details(self.project, self.record.value["media"])
                if not info.fits(self.kind):
                    self.fail("Wrong media type.")
                return info
            self.project.media_path(self.record["media"])
        if not self.path.is_file():
            self.fail("File missing.")
        try:
            if full and fingerprint(self.path) != (
                self.record.value["size_bytes"],
                self.record.value["sha256"],
            ):
                raise ProjectError("Size or SHA-256 mismatch.")
            media = probe(self.path)
        except OSError:
            self.fail("File is unreadable.")
        except ProjectError as exc:
            self.fail(str(exc))
        if not media.fits(self.kind) or media.mime != self.record.value["mime_type"]:
            self.fail("Media type mismatch.")
        return media


def _candidate(project, asset, record):
    record.fields(
        (
            "id",
            "media" if project.portable else "path",
            "sha256",
            "size_bytes",
            "mime_type",
            "origin",
            "created_at",
        ),
        (
            "width",
            "height",
            "duration",
            "fps",
            "audio_fps",
            "channels",
            "codec",
            "audio_codec",
            "run",
        ),
    )
    record["id"].text()
    record["mime_type"].text()
    if record["origin"].text() == "generated":
        if "run" not in record.value or not re.fullmatch(
            r"run-[A-Za-z0-9_-]+", record["run"].text()
        ):
            record.fail("A generated candidate needs a valid run ID.")
    elif record.value["origin"] != "imported" or "run" in record.value:
        record["origin"].fail("Use imported without a run or generated with a run.")
    _timestamp(record["created_at"])
    record["size_bytes"].positive(integer=True)
    if not re.fullmatch("[0-9a-f]{64}", record["sha256"].text()):
        record["sha256"].fail("Expected a SHA-256 digest of 64 hexadecimal digits.")
    for key in ("width", "height", "duration", "fps", "audio_fps", "channels"):
        if key in record.value:
            record[key].positive(integer=key not in {"duration", "fps"})
    for key in ("codec", "audio_codec"):
        if key in record.value:
            record[key].text()
    if project.portable:
        from .storage.objects import cached

        path = cached(project, record["media"].text(), fetch=False)
        entry = project.dictionary[record.value["media"]]
        if (
            entry["size_bytes"] != record.value["size_bytes"]
            or entry["mime_type"] != record.value["mime_type"]
        ):
            record.fail("Candidate and dictionary metadata differ.")
        if path.stem != record.value["sha256"]:
            record.fail("Candidate and dictionary hashes differ.")
        return Candidate(asset["id"].text(), asset["kind"].text(), record, path, project)
    path = project.media_path(record["path"])
    if path == project.media or not path.is_relative_to(project.media):
        record["path"].fail(f"“{record['path'].value}” is outside the media directory.")
    return Candidate(asset["id"].text(), asset["kind"].text(), record, path)


class Catalog:
    def __init__(self, project: Project):
        self.project = project
        self.manifest = project.document(project.file("assets"))
        self.manifest.fields(
            ("assets",), ("media", "media_notes", "media_origins") if project.portable else ()
        )
        if project.portable:
            from .storage.objects import validate

            project.dictionary = self.manifest.value.setdefault("media", {})
            validate(project.dictionary)
        self.assets: dict[str, Field] = {}
        self.candidates: dict[str, Candidate] = {}
        self.paths: dict[Path, Candidate] = {}
        self.files: dict[tuple[int, int], Candidate] = {}
        for asset in self.manifest["assets"].items():
            asset.fields(("id", "kind", "description", "candidates"), ("selection", "approval"))
            name = asset["id"].text()
            if name in self.assets:
                asset["id"].fail(f"Duplicate asset ID “{name}”.")
            self.assets[name] = asset
            if asset["kind"].text() not in FOLDERS:
                asset["kind"].fail("Unknown media type.")
            asset["description"].text()
            for item in asset["candidates"].items():
                candidate = _candidate(project, asset, item)
                if candidate.id in self.candidates:
                    item["id"].fail(f"Duplicate candidate ID “{candidate.id}”.")
                if not project.portable and self.registered(candidate.path):
                    item["path"].fail("File already registered.")
                self.candidates[candidate.id] = candidate
                self.paths[candidate.path] = candidate
                if candidate.path.is_file():
                    self.files[_identity(candidate.path)] = candidate
            for key, when in DECISIONS.items():
                if key in asset.value:
                    decision = asset[key]
                    decision.fields(("candidate", "actor", when))
                    decision["actor"].text()
                    _timestamp(decision[when])
                    self.get_candidate(name, decision["candidate"])

        if project.portable:
            from .media_notes import validate as validate_notes

            validate_notes(self)

    def registered(self, path: Path):
        if path in self.paths:
            return self.paths[path]
        if path.is_file():
            return self.files.get(_identity(path))
        return None

    def get_asset(self, name):
        if name not in self.assets:
            raise ProjectError(f"Unknown asset “{name}”.")
        return self.assets[name]

    def get_candidate(self, name, field):
        candidate = self.candidates.get(field.text())
        if candidate is None or candidate.asset != name:
            field.fail(f"Candidate “{field.value}” does not belong to asset “{name}”.")
        return candidate

    def validate(self, *, full):
        for candidate in self.candidates.values():
            candidate.verify(full=full)
        for name, asset in self.assets.items():
            selected = asset.value.get("selection", {}).get("candidate")
            approved = asset.value.get("approval", {}).get("candidate")
            if selected and approved and selected != approved:
                yield f"Note – Asset {name} · selection {selected} differs from approval {approved}."

    def _save(self):
        path = resolve(self.project.root, self.project.file("assets"))
        write_yaml(path, self.manifest.value)

    def decide(self, name, choice: str | None):
        asset = self.get_asset(name)
        if choice is None:
            if "selection" not in asset.value:
                asset.fail("Select a candidate first.")
            key = "approval"
            candidate = self.get_candidate(name, asset["selection"]["candidate"])
        else:
            key = "selection"
            candidate = self.get_candidate(name, Field(choice, "Command line", "candidate"))
        candidate.verify()
        asset.value[key] = {"candidate": candidate.id, "actor": _actor(), DECISIONS[key]: _now()}
        self._save()
        return candidate.id

    def add_stored(self, name, mid, data, media, identifier=None, run_id=None, generation=None):
        """Attach a verified SSH receipt without downloading another copy."""
        project = self.project
        asset = self.get_asset(name)
        if not project.portable or not media.fits(asset["kind"].text()):
            raise ProjectError("Incompatible asset or storage type.")
        identifier = identifier or "cand-" + uuid4().hex
        # A read-only catalog opened while planning a job can replace project.dictionary.
        # Publish the candidate and its portable identity in the same manifest write.
        project.dictionary = self.manifest.value["media"]
        if mid in project.dictionary and project.dictionary[mid]["sha256"] != data["sha256"]:
            raise ProjectError("Media ID already bound.")
        project.dictionary.setdefault(mid, {**data, "name": mid})
        record = dict(
            id=identifier,
            media=mid,
            sha256=data["sha256"],
            size_bytes=data["size_bytes"],
            mime_type=media.mime,
            origin="generated" if run_id else "imported",
            created_at=_now(),
            **media.properties,
        )
        if run_id:
            record["run"] = run_id
        if generation is not None:
            from .provenance import validate_origins

            self.manifest.value.setdefault("media_origins", {})[mid] = generation
            validate_origins(self)
        asset.value["candidates"].append(record)
        self._save()
        self.candidates[identifier] = _candidate(project, asset, Field(record, self.manifest.file))
        return identifier

    def add(
        self,
        name: str,
        source: Path,
        *,
        run_id=None,
        candidate_id=None,
        media_id=None,
        placement=None,
        generation=None,
    ):
        asset = self.get_asset(name)
        kind = asset["kind"].text()
        source = source.resolve()
        media = probe(source)
        if not media.fits(kind):
            asset["kind"].fail(f"Source does not match media type {kind} of asset “{name}”.")
        identifier = candidate_id or "cand-" + uuid4().hex
        if identifier in self.candidates or not re.fullmatch(r"cand-[0-9a-f]{32}", identifier):
            raise ProjectError("Invalid or duplicate candidate ID.")
        project = self.project
        if project.portable:
            from .storage.connection import Registry, check_name
            from .storage.objects import describe

            mid = check_name(media_id or identifier)
            data = describe(source)
            if mid in project.dictionary and project.dictionary[mid]["sha256"] != data["sha256"]:
                raise ProjectError("Media ID already bound.")
            Registry(project).send(source, data, **(placement or {}))
            return self.add_stored(name, mid, data, media, identifier, run_id, generation)
        reuse = (
            run_id is None
            and source.is_relative_to(project.media)
            and not self.registered(source)
            and not any(p.is_file() and source.samefile(p) for p in project.direct)
        )
        target = source
        if not reuse:
            folder = project.media.relative_to(project.root) / FOLDERS[kind]
            relative = folder / f"{identifier}.{media.extension}"
            target = resolve(project.root, Field(str(relative), "Import", "path"))
            if (
                not target.is_relative_to(project.media)
                or target != project.root / relative
                or target in self.paths
            ):
                raise ProjectError("Invalid destination for media import.")
        project.sources.add(target.relative_to(project.root))
        project.check_git()
        created = False
        temporary = None
        try:
            if not reuse:
                target.parent.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as out:
                    temporary = Path(out.name)
                    with source.open("rb") as stream:
                        shutil.copyfileobj(stream, out)
                    out.flush()
                    os.fsync(out.fileno())
                if probe(temporary) != media or fingerprint(temporary) != fingerprint(source):
                    raise ProjectError("Import source changed while copying.")
                # Ein harter Link veröffentlicht nur die vollständige Kopie.
                # Ein bereits vorhandener Name wird niemals überschrieben.
                os.link(temporary, target)
                created = True
                sync_directory(target.parent)
            size, digest = fingerprint(target)
            record = {
                "id": identifier,
                "path": target.relative_to(project.root).as_posix(),
                "sha256": digest,
                "size_bytes": size,
                "mime_type": media.mime,
                "origin": "generated" if run_id else "imported",
                **({"run": run_id} if run_id else {}),
                "created_at": _now(),
                **media.properties,
            }
            previous = asset.value["candidates"]
            asset.value["candidates"] = [*previous, record]
            try:
                self._save()
            except BaseException:
                asset.value["candidates"] = previous
                raise
            created = False
            candidate = _candidate(project, asset, Field(record, self.manifest.file))
            self.candidates[identifier] = candidate
            self.paths[target] = candidate
            self.files[_identity(target)] = candidate
        except BaseException:
            if created:
                target.unlink(missing_ok=True)
            raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return identifier
