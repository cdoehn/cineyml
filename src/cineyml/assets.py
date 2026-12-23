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
        field.fail("Erwarte einen Zeitpunkt mit Zeitzone.")


def _actor():
    config = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "cineyml/config.yml"
    )
    if config.is_file():
        doc = load_yaml(config, "Benutzerkonfiguration")
        if not isinstance(doc.value, dict):
            doc.fail("Eine Zuordnung wird erwartet.")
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

    @property
    def id(self):
        return self.record["id"].text()

    def fail(self, reason):
        self.record["path"].fail(
            f"Asset {self.asset}, Kandidat {self.id}, „{self.record['path'].value}“ — {reason}"
        )

    def verify(self, *, full=True) -> Media:
        if not self.path.is_file():
            self.fail("Datei fehlt.")
        try:
            if full and fingerprint(self.path) != (
                self.record.value["size_bytes"],
                self.record.value["sha256"],
            ):
                raise ProjectError("Größe oder SHA-256 stimmt nicht.")
            media = probe(self.path)
        except OSError:
            self.fail("Datei nicht lesbar.")
        except ProjectError as exc:
            self.fail(str(exc))
        if not media.fits(self.kind) or media.mime != self.record.value["mime_type"]:
            self.fail("Medientyp passt nicht.")
        return media


def _candidate(project, asset, record):
    record.fields(
        ("id", "path", "sha256", "size_bytes", "mime_type", "origin", "created_at"),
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
            record.fail("Ein erzeugter Kandidat benötigt eine gültige Lauf-ID.")
    elif record.value["origin"] != "imported" or "run" in record.value:
        record["origin"].fail("Erwarte imported ohne Lauf oder generated mit Lauf.")
    _timestamp(record["created_at"])
    record["size_bytes"].positive(integer=True)
    if not re.fullmatch("[0-9a-f]{64}", record["sha256"].text()):
        record["sha256"].fail("Erwarte einen SHA-256-Wert mit 64 Hexadezimalstellen.")
    for key in ("width", "height", "duration", "fps", "audio_fps", "channels"):
        if key in record.value:
            record[key].positive(integer=key not in {"duration", "fps"})
    for key in ("codec", "audio_codec"):
        if key in record.value:
            record[key].text()
    path = project.media_path(record["path"])
    if path == project.media or not path.is_relative_to(project.media):
        record["path"].fail(f"„{record['path'].value}“ liegt außerhalb des Medienordners.")
    return Candidate(asset["id"].text(), asset["kind"].text(), record, path)


class Catalog:
    def __init__(self, project: Project):
        self.project = project
        self.manifest = project.document(project.file("assets"))
        self.manifest.fields(("assets",))
        self.assets: dict[str, Field] = {}
        self.candidates: dict[str, Candidate] = {}
        self.paths: dict[Path, Candidate] = {}
        self.files: dict[tuple[int, int], Candidate] = {}
        for asset in self.manifest["assets"].items():
            asset.fields(("id", "kind", "description", "candidates"), ("selection", "approval"))
            name = asset["id"].text()
            if name in self.assets:
                asset["id"].fail(f"Doppelte Asset-ID „{name}“.")
            self.assets[name] = asset
            if asset["kind"].text() not in FOLDERS:
                asset["kind"].fail("Unbekannte Medienart.")
            asset["description"].text()
            for item in asset["candidates"].items():
                candidate = _candidate(project, asset, item)
                if candidate.id in self.candidates:
                    item["id"].fail(f"Doppelte Kandidaten-ID „{candidate.id}“.")
                if self.registered(candidate.path):
                    item["path"].fail("Die Datei ist bereits registriert.")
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

    def registered(self, path: Path):
        if path in self.paths:
            return self.paths[path]
        if path.is_file():
            return self.files.get(_identity(path))
        return None

    def get_asset(self, name):
        if name not in self.assets:
            raise ProjectError(f"Unbekanntes Asset „{name}“.")
        return self.assets[name]

    def get_candidate(self, name, field):
        candidate = self.candidates.get(field.text())
        if candidate is None or candidate.asset != name:
            field.fail(f"Der Kandidat „{field.value}“ gehört nicht zum Asset „{name}“.")
        return candidate

    def validate(self, *, full):
        for candidate in self.candidates.values():
            candidate.verify(full=full)
        for name, asset in self.assets.items():
            selected = asset.value.get("selection", {}).get("candidate")
            approved = asset.value.get("approval", {}).get("candidate")
            if selected and approved and selected != approved:
                yield f"Hinweis – Asset {name} · Auswahl {selected} weicht von Freigabe {approved} ab."

    def _save(self):
        path = resolve(self.project.root, self.project.file("assets"))
        write_yaml(path, self.manifest.value)

    def decide(self, name, choice: str | None):
        asset = self.get_asset(name)
        if choice is None:
            if "selection" not in asset.value:
                asset.fail("Zuerst einen Kandidaten auswählen.")
            key = "approval"
            candidate = self.get_candidate(name, asset["selection"]["candidate"])
        else:
            key = "selection"
            candidate = self.get_candidate(name, Field(choice, "Kommandozeile", "candidate"))
        candidate.verify()
        asset.value[key] = {"candidate": candidate.id, "actor": _actor(), DECISIONS[key]: _now()}
        self._save()
        return candidate.id

    def add(self, name: str, source: Path, *, run_id=None, candidate_id=None):
        asset = self.get_asset(name)
        kind = asset["kind"].text()
        source = source.resolve()
        media = probe(source)
        if not media.fits(kind):
            asset["kind"].fail(f"Quelle passt nicht zur Medienart {kind} des Assets „{name}“.")
        identifier = candidate_id or "cand-" + uuid4().hex
        if identifier in self.candidates or not re.fullmatch(r"cand-[0-9a-f]{32}", identifier):
            raise ProjectError("Die Kandidaten-ID ist ungültig oder bereits vergeben.")
        project = self.project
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
                raise ProjectError("Unzulässiges Ziel für den Medienimport.")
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
                    raise ProjectError("Die Importquelle wurde während des Kopierens verändert.")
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
