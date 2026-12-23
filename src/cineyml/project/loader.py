"""Das Projektmanifest ist der gemeinsame Einstieg für alle Projektbefehle."""

import re
from dataclasses import dataclass, field
from fractions import Fraction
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
    cut_id: str = "main"
    frozen: dict | None = None
    inputs: dict[str, str] = field(default_factory=dict)
    bindings: dict[str, str] = field(default_factory=dict)
    reporting: bool = False
    review: Field | None = None
    layout: Field | None = None
    finish: Field | None = None

    @property
    def fps(self):
        return Fraction(self.manifest.value["render"]["fps"])

    def bind(self, path, digest):
        key = path.relative_to(self.root).as_posix()
        if self.frozen and self.frozen["media"].get(key) != digest:
            raise ProjectError(f"Gebundene Quelle „{key}“ stimmt nicht mit der Abnahme überein.")
        self.bindings[key] = digest

    def document(self, ref: Field, *, exact=False) -> Field:
        path = resolve(self.root, ref)
        if self.frozen:
            if ref.value not in self.frozen["documents"]:
                ref.fail("Dokument fehlt in der Abnahme.")
            text = self.frozen["documents"][ref.value]
        elif not path.is_file():
            ref.fail(f"Projektdatei „{ref.value}“ fehlt oder ist nicht lesbar.")
        else:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeError:
                ref.fail("Ungültiges YAML. Erwarte UTF-8.")
        self.inputs[ref.value] = text
        self.metadata.add(path.relative_to(self.root))
        return load_yaml(path, ref.value, exact=exact, text=text)

    def media_path(self, ref: Field) -> Path:
        path = resolve(self.root, ref)
        self.sources.add(path.relative_to(self.root))
        return path

    def check_git(self):
        folders = {p.relative_to(self.root) for p in (self.media, self.output)}
        git.check_exclusions(self.root, folders, self.sources, self.metadata | {Path(".gitignore")})

    def file(self, kind: str) -> Field:
        return self.manifest["files"][kind]


def check_id(ref):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", ref.text()):
        ref.fail("Fassungs-ID aus Buchstaben, Ziffern, Bindestrich oder Unterstrich erwartet.")
    return ref.value


def open_project(directory: str | None, cut_id=None, *, frozen=None) -> Project:
    root = find_root(directory)
    source = resolve(root, Field("cineyml.yml", "cineyml.yml"))
    if not source.is_file():
        raise ProjectError("cineyml.yml — Das Projektmanifest ist keine lesbare Datei.")
    try:
        original = (
            frozen["documents"]["cineyml.yml"] if frozen else source.read_text(encoding="utf-8")
        )
    except UnicodeError:
        raise ProjectError("cineyml.yml — Ungültiges YAML. Erwarte UTF-8.") from None
    doc = load_yaml(source, "cineyml.yml", exact=True, text=original)
    doc.fields(
        ("cineyml_version", "project", "files", "storage", "render"), ("generation_profile", "cuts")
    )
    if doc["cineyml_version"].text() != "1.1":
        doc["cineyml_version"].fail('Erwartet wird das Projektformat "1.1".')
    info = doc["project"]
    info.fields(("id", "title"))
    info["id"].text()
    info["title"].text()
    files = doc["files"]
    files.fields(("screenplay", "timeline", "assets"), ("generation", "runs_dir", "bible"))
    cut_id = "main" if cut_id is None else check_id(Field(cut_id, "Kommandozeile", "cut"))
    outputs = set()
    if "cuts" in doc.value:
        cuts = doc["cuts"]
        if not isinstance(cuts.value, dict):
            cuts.fail("Erwarte Fassungen mit IDs.")
        outputs.add(
            resolve(
                root,
                Field(
                    doc["render"].fields(
                        ("output",), ("width", "height", "fps", "audio_fps", "strict")
                    )["output"],
                    doc.file,
                    "render.output",
                ),
            )
        )
        for name in cuts.value:
            item = cuts[name]
            check_id(Field(name, item.file, item.key))
            if name == "main":
                item.fail("main bezeichnet die Standardfassung.")
            item.fields(("timeline", "output"), ("fps",))
            resolve(root, item["timeline"])
            path = resolve(root, item["output"])
            if (
                path in outputs
                or path.suffix.lower() != ".mp4"
                or any(p.exists() and path.exists() and p.samefile(path) for p in outputs)
            ):
                item.fail("Jede Fassung braucht ein eigenes MP4-Ausgabeziel.")
            outputs.add(path)
            if "fps" in item.value:
                item["fps"].positive()
            if name == cut_id:
                files.value["timeline"] = item.value["timeline"]
                for k in ("output", "fps"):
                    if k in item.value:
                        doc["render"].value[k] = item.value[k]
    if cut_id != "main" and cut_id not in doc.value.get("cuts", {}):
        raise ProjectError(f"Unbekannte Fassung „{cut_id}“.")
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
    for path in outputs:
        if not path.is_relative_to(output) or path == output or path.is_dir():
            raise ProjectError("Alle Fassungen benötigen Ziele im Ausgabeordner.")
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
    project.cut_id = cut_id
    project.frozen = frozen
    project.inputs["cineyml.yml"] = original
    project.metadata.update({Path("cineyml.yml"), source.relative_to(root)})
    return project
