"""Das Projektmanifest ist der gemeinsame Einstieg für alle Projektbefehle."""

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
    direct: dict[Path, Field] = field(default_factory=dict)

    def document(self, ref: Field, *, exact=False) -> Field:
        path = resolve(self.root, ref)
        if not path.is_file():
            ref.fail(f"Projektdatei „{ref.value}“ fehlt oder ist nicht lesbar.")
        self.metadata.add(path.relative_to(self.root))
        return load_yaml(path, ref.value, exact=exact)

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
    doc = load_yaml(source, "cineyml.yml", exact=True)
    doc.fields(
        ("cineyml_version", "project", "files", "storage", "render"), ("generation_profile",)
    )
    if doc["cineyml_version"].text() != "1.1":
        doc["cineyml_version"].fail('Erwartet wird das Projektformat "1.1".')
    info = doc["project"]
    info.fields(("id", "title"))
    info["id"].text()
    info["title"].text()
    files = doc["files"]
    files.fields(("screenplay", "timeline", "assets"), ("generation", "runs_dir", "bible"))
    if "generation_profile" in doc.value:
        doc["generation_profile"].text()
        if "generation" not in files.value:
            files.fail("generation_profile benötigt files.generation.")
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
