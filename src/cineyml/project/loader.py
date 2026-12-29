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
    variant: str | None = None
    reporting: bool = False
    review: Field | None = None
    layout: Field | None = None
    finish: Field | None = None
    proposed: dict[Path, str] = field(default_factory=dict)

    metadata_only: bool = False
    verified: dict = field(default_factory=dict)
    dictionary: dict | None = None
    verify_references: bool = False

    @property
    def portable(self):
        return self.manifest.value["cineyml_version"] == "2.0"

    def source_key(self, path):
        if self.portable:
            for name, rec in (self.dictionary or {}).items():
                if rec["sha256"] == path.stem:
                    return name
            raise ProjectError("Source has no portable identity.")
        return path.relative_to(self.root).as_posix()

    @property
    def fps(self):
        return Fraction(self.manifest.value["render"]["fps"])

    def bind(self, path, digest, mid=None):
        key = mid if self.portable and mid else self.source_key(path)
        if self.frozen and self.frozen["media"].get(key) != digest:
            raise ProjectError(f"Bound source “{key}” does not match approval.")
        self.bindings[key] = digest

    def document(self, ref: Field, *, exact=False) -> Field:
        path = resolve(self.root, ref)
        if self.frozen:
            if ref.value not in self.frozen["documents"]:
                ref.fail("Document missing from approval.")
            text = self.frozen["documents"][ref.value]
        elif path in self.proposed:
            text = self.proposed[path]
        elif not path.is_file():
            ref.fail(f"Project file “{ref.value}” is missing or unreadable.")
        else:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeError:
                ref.fail("Invalid YAML. Expected UTF-8.")
        self.inputs[ref.value] = text
        self.metadata.add(path.relative_to(self.root))
        return load_yaml(path, ref.value, exact=exact, text=text)

    def media_path(self, ref: Field) -> Path:
        if self.portable:
            from ..storage.objects import cached

            path = cached(self, ref.text())
        else:
            path = resolve(self.root, ref)
        if not self.portable or path.is_relative_to(self.root):
            self.sources.add(path.relative_to(self.root))
        return path

    def check_git(self):
        folders = {p.relative_to(self.root) for p in (self.media, self.output)}
        git.check_exclusions(self.root, folders, self.sources, self.metadata | {Path(".gitignore")})

    def file(self, kind: str) -> Field:
        return self.manifest["files"][kind]


def check_id(ref):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", ref.text()):
        ref.fail("Cut ID must use letters, digits, hyphens or underscores.")
    return ref.value


def open_project(directory: str | None, cut_id=None, *, frozen=None, proposed=None) -> Project:
    root = find_root(directory)
    source = resolve(root, Field("cineyml.yml", "cineyml.yml"))
    if not source.is_file():
        raise ProjectError("cineyml.yml — Project manifest is unreadable.")
    try:
        original = (
            frozen["documents"]["cineyml.yml"]
            if frozen
            else proposed[source]
            if proposed and source in proposed
            else source.read_text(encoding="utf-8")
        )
    except UnicodeError:
        raise ProjectError("cineyml.yml — Invalid YAML. Expected UTF-8.") from None
    doc = load_yaml(source, "cineyml.yml", exact=True, text=original)
    doc.fields(
        ("cineyml_version", "project", "files", "storage", "render"),
        ("generation_profile", "cuts", "encoding", "mastering", "variants", "default_variant"),
    )
    if doc["cineyml_version"].text() not in ("1.1", "2.0"):
        doc["cineyml_version"].fail("Expected project format 2.0 or a 1.1 migration source.")
    if "variants" in doc.value:
        doc.value["variants"] = load_yaml(source, "cineyml.yml", text=original).value["variants"]
    if "mastering" in doc.value:
        # Keep user decimals in creative tools as JSON-compatible numbers.
        doc.value["mastering"] = load_yaml(source, "cineyml.yml", text=original).value["mastering"]
        from ..mastering import config

        config(doc["mastering"])
    if "encoding" in doc.value:
        from ..encoding import configuration

        configuration(doc.value["encoding"])
    info = doc["project"]
    info.fields(("id", "title"))
    info["id"].text()
    info["title"].text()
    files = doc["files"]
    files.fields(("screenplay", "timeline", "assets"), ("generation", "runs_dir", "bible"))
    cut_id = "main" if cut_id is None else check_id(Field(cut_id, "Command line", "cut"))
    outputs = set()
    if "cuts" in doc.value:
        cuts = doc["cuts"]
        if not isinstance(cuts.value, dict):
            cuts.fail("Expected cuts with IDs.")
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
                item.fail("main is the default cut.")
            item.fields(("timeline", "output"), ("fps",))
            resolve(root, item["timeline"])
            path = resolve(root, item["output"])
            if (
                path in outputs
                or path.suffix.lower() != ".mp4"
                or any(p.exists() and path.exists() and p.samefile(path) for p in outputs)
            ):
                item.fail("Each cut needs its own MP4 target.")
            outputs.add(path)
            if "fps" in item.value:
                item["fps"].positive()
            if name == cut_id:
                files.value["timeline"] = item.value["timeline"]
                for k in ("output", "fps"):
                    if k in item.value:
                        doc["render"].value[k] = item.value[k]
    if cut_id != "main" and cut_id not in doc.value.get("cuts", {}):
        raise ProjectError(f"Unknown cut “{cut_id}”.")
    if "generation_profile" in doc.value:
        doc["generation_profile"].text()
        if "generation" not in files.value:
            files.fail("generation_profile requires files.generation.")
    for name in files.value:
        resolve(root, files[name])
    storage = doc["storage"]
    if doc.value["cineyml_version"] == "2.0":
        storage.fields(("output_dir",))
        media = root / ".cineyml/cache"
        if resolve(root, Field(".cineyml/cache", "Private cache")) != media:
            storage.fail("Cache links are not allowed.")
    else:
        storage.fields(("media_dir", "output_dir"))
        media = resolve(root, storage["media_dir"])
    output = resolve(root, storage["output_dir"])
    for path in outputs:
        if not path.is_relative_to(output) or path == output or path.is_dir():
            raise ProjectError("All cuts need targets inside the output directory.")
    for key, path in (("media_dir", media), ("output_dir", output)):
        if path == root or (path.exists() and not path.is_dir()):
            storage.fail("Expected a project subdirectory.")
    render = doc["render"]
    render.fields(("output", "width", "height", "fps", "audio_fps", "strict"))
    render["strict"].boolean()
    for setting in ("width", "height", "audio_fps"):
        render[setting].positive(integer=True)
    render["fps"].positive()

    target = render["output"]
    requested = Path(target.text())
    if requested.suffix.lower() != ".mp4":
        target.fail("Expected an MP4 file path.")
    film = resolve(root, target)
    preview_name = requested.with_suffix(".animatic.mp4")
    preview = resolve(root, Field(str(preview_name), target.file, "render.output (preview)"))
    if any(p == output or not p.is_relative_to(output) or p.is_dir() for p in (film, preview)):
        target.fail(f"“{target.value}” must be an MP4 file inside storage.output_dir.")
    if film == preview or (film.exists() and preview.exists() and film.samefile(preview)):
        target.fail("Film and preview require distinct targets.")
    project = Project(root, doc, media, output, film, preview)
    project.cut_id = cut_id
    project.frozen = frozen
    project.proposed = proposed or {}
    project.inputs["cineyml.yml"] = original
    project.metadata.update({Path("cineyml.yml"), source.relative_to(root)})
    from ..variants import configuration

    configuration(project, outputs)
    return project
