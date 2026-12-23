"""Das Projektmanifest ist der gemeinsame Einstieg für alle Projektbefehle."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from . import git
from .data import Field, ProjectError, load_yaml
from .paths import find_root, resolve


@dataclass
class Project:
    root: Path
    manifest: Field
    media: Path
    output: Path
    film: Path
    preview: Path
    metadata: set[Path] = field(default_factory=set)
    sources: set[Path] = field(default_factory=set)

    def document(self, ref: Field) -> Field:
        path = resolve(self.root, ref)
        if not path.is_file():
            ref.fail(f"Projektdatei „{ref.value}“ fehlt oder ist nicht lesbar.")
        self.metadata.add(path.relative_to(self.root))
        return load_yaml(path, ref.value)

    def media_path(self, ref: Field) -> Path:
        path = resolve(self.root, ref)
        self.sources.add(path.relative_to(self.root))
        return path

    def check_git(self):
        folders = {p.relative_to(self.root) for p in (self.media, self.output)}
        git.check_exclusions(self.root, folders, self.sources, self.metadata | {Path(".gitignore")})

    def file(self, kind: str) -> Field:
        return self.manifest["files"][kind]


def open_project(directory: str | None) -> Project:
    root = find_root(directory)
    source = resolve(root, Field("cineyml.yml", "cineyml.yml"))
    if not source.is_file():
        raise ProjectError("cineyml.yml — Das Projektmanifest ist keine lesbare Datei.")
    doc = load_yaml(source, "cineyml.yml")
    doc.fields(("cineyml_version", "project", "files", "storage", "render"))
    if doc["cineyml_version"].text() != "1.1":
        doc["cineyml_version"].fail('Erwartet wird das Projektformat "1.1".')
    info = doc["project"]
    info.fields(("id", "title"))
    info["id"].text()
    info["title"].text()
    files = doc["files"]
    files.fields(("screenplay", "timeline", "assets"))
    for name in files.value:
        resolve(root, files[name])
    storage = doc["storage"]
    storage.fields(("media_dir", "output_dir"))
    media = resolve(root, storage["media_dir"])
    output = resolve(root, storage["output_dir"])
    for key, path in (("media_dir", media), ("output_dir", output)):
        if path == root or (path.exists() and not path.is_dir()):
            storage[key].fail("Erwarte einen Unterordner im Projekt.")
    render = doc["render"]
    render.fields(("output", "width", "height", "fps", "audio_fps", "strict"))
    render["strict"].boolean()
    for setting in ("width", "height", "audio_fps"):
        render[setting].positive(integer=True)
    render["fps"].positive()

    target = render["output"]
    requested = Path(target.text())
    if requested.suffix.lower() != ".mp4":
        target.fail("Erwarte den Pfad einer MP4-Datei.")
    film = resolve(root, target)
    preview_name = requested.with_suffix(".animatic.mp4")
    preview = resolve(root, Field(str(preview_name), target.file, "render.output (Vorschau)"))
    if any(p == output or not p.is_relative_to(output) or p.is_dir() for p in (film, preview)):
        target.fail(f"„{target.value}“ muss eine MP4-Datei innerhalb von storage.output_dir sein.")
    if film == preview or (film.exists() and preview.exists() and film.samefile(preview)):
        target.fail("Film und Vorschau benötigen verschiedene Ziele.")
    project = Project(root, doc, media, output, film, preview)
    project.metadata.update({Path("cineyml.yml"), source.relative_to(root)})
    return project


def check_assets(project: Project, *, full: bool) -> dict[str, Field]:
    manifest = project.document(project.file("assets"))
    manifest.fields(("assets",))
    assets = {}
    for asset in manifest["assets"].items():
        asset.fields(("id", "kind", "description", "candidates"), ("selection", "approval"))
        name = asset["id"].text()
        if name in assets:
            asset["id"].fail(f"Doppelte Asset-ID „{name}“.")
        assets[name] = asset
        if asset["kind"].text() not in ("image", "video", "speech", "sound", "music"):
            asset["kind"].fail("Unbekannte Medienart.")
        asset["description"].text()
        for candidate in asset["candidates"].items():
            if not isinstance(candidate.value, dict) or "path" not in candidate.value:
                candidate.fail("Kandidat ohne Dateipfad.")
            ref = candidate["path"]
            path = project.media_path(ref)
            if not path.is_relative_to(project.media) or not path.is_file():
                ref.fail(f"„{ref.value}“ ist keine Datei im Medienordner.")
            if full:
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if (
                    candidate.value.get("size_bytes") != path.stat().st_size
                    or candidate.value.get("sha256") != digest
                ):
                    ref.fail(
                        f"Asset {name}, Kandidat {candidate.value.get('id', '?')} — Größe oder SHA-256 von „{ref.value}“ stimmt nicht."
                    )
    return assets
