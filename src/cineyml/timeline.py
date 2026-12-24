"""Szenenteile in Schnittreihenfolge auflösen. Eine Datei bestimmt keine Reihenfolge."""

from dataclasses import dataclass
from pathlib import Path

from .assets import Catalog
from .project.data import Field
from .project.loader import Project
from .project.paths import resolve
from .screenplay import Screenplay
from .timecode import normalize


@dataclass(frozen=True)
class Shot:
    source: Field
    includes: tuple[Field, ...]

    @property
    def id(self) -> str:
        return self.source.value.get("occurrence", self.definition)

    @property
    def definition(self) -> str:
        return self.source.value["id"]

    @property
    def scene(self) -> str:
        return self.source.value["scene"]

    @property
    def beats(self) -> tuple[str, ...]:
        return tuple(self.source.value.get("beats", ()))


def _expand(project: Project):
    start = project.file("timeline")
    active: set[Path] = set()
    pending = [(start, (), None)]
    while pending:
        reference, chain, iterator = pending.pop()
        path = resolve(project.root, reference)
        if iterator is None:
            if path in active:
                reference.fail(f"Cycle in include “{reference.value}”.")
            active.add(path)
            doc = project.document(reference, exact=True)
            if project.portable:
                from .storage.objects import media_fields

                media_fields(doc.value)
            doc.fields(("timeline",), () if chain else ("review", "tracks", "finish"))
            if not chain and "finish" in doc.value:
                project.finish = doc["finish"]
            if not chain and "tracks" in doc.value:
                project.layout = doc["tracks"]
            if not chain and "review" in doc.value:
                project.review = doc["review"]
            iterator = iter(doc["timeline"].items())
        for entry in iterator:
            if not isinstance(entry.value, dict):
                entry.fail("Expected a shot or include.")
            if "use" in entry.value:
                entry.fields(("use",), ("occurrence", "duration", "start", "end", "speed"))
                definition = project.document(entry["use"], exact=True)
                if project.portable:
                    media_fields(definition.value)
                definition.fields(("timeline",))
                items = definition["timeline"].items()
                if (
                    len(items) != 1
                    or not isinstance(items[0].value, dict)
                    or "id" not in items[0].value
                ):
                    entry.fail("use requires a file containing a single shot definition.")
                data = dict(items[0].value)
                if set(entry.value) & {"start", "end", "duration"}:
                    for k in ("start", "end", "duration"):
                        data.pop(k, None)
                data.update({k: v for k, v in entry.value.items() if k != "use"})
                yield Shot(
                    normalize(Field(data, entry.file, entry.key), project.fps),
                    (*chain, entry["use"]),
                )
                continue
            if "include" not in entry.value:
                yield Shot(normalize(entry, project.fps), chain)
                continue
            entry.fields(("include",))
            ref = entry["include"]
            pending.append((reference, chain, iterator))
            pending.append((ref, (*chain, ref), None))
            break
        else:
            active.remove(path)


def _source(project: Project, assets: dict[str, Field], ref: Field, *, picture: bool):
    if isinstance(ref.value, str):
        path = project.media_path(ref)
        if project.portable:
            for name, asset in assets.items():
                if any(c["media"] == ref.value for c in asset.value["candidates"]):
                    ref.fail(f"Registered candidate. Use asset “{name}”.")
        else:
            project.direct[path] = ref
        if not path.is_file() and not project.reporting and not project.metadata_only:
            ref.fail(f"Media source “{ref.value}” is missing.")
        return
    if picture:
        ref.fields(("asset",))
    if "asset" not in ref.value or "file" in ref.value:
        ref.fail("Expected file or asset.")
    name = ref["asset"].text()
    if name not in assets:
        ref["asset"].fail(f"Unknown asset “{name}”.")
    kinds = ("image", "video") if picture else ("sound", "speech", "music")
    if assets[name].value["kind"] not in kinds:
        ref["asset"].fail(f"Asset “{name}” has the wrong media type.")


def _links(project: Project, script: Screenplay, assets: dict[str, Field], shot: Shot):
    row = shot.source
    row.fields(
        ("id", "scene", "source"),
        (
            "duration",
            "occurrence",
            "events",
            "speed",
            "frame_map",
            "inspection",
            "references",
            "effects",
            "color",
            "profile",
            "start",
            "end",
            "beats",
            "description",
            "motion",
            "shake",
            "homography",
            "transition",
            "audio_transition",
            "ambience",
            "sfx",
            "j_cut",
            "l_cut",
            "preview_candidate",
            "states",
            "visual_style",
            "sound_style",
            "direction",
            "video_audio",
        ),
    )
    row["id"].text()
    if "occurrence" in row.value:
        row["occurrence"].text()
    if row["scene"].text() not in script.scenes:
        row["scene"].fail(f"Unknown scene “{shot.scene}”.")
    if "beats" in row.value:
        for unit in row["beats"].items():
            if unit.text() not in script.beats[shot.scene]:
                unit.fail(f"Beat does not belong to scene “{shot.scene}”.")
    if "source" in row.value and not isinstance(row.value["source"], (str, dict)):
        row["source"].fail("Expected picture source or asset.")
    _source(project, assets, row["source"], picture=True)
    for name in ("ambience", "sfx", "j_cut"):
        if name not in row.value:
            continue
        tracks = [row[name]] if name == "j_cut" else row[name].items()
        for track in tracks:
            settings = {"ambience": ("loop",), "sfx": ("at", "dialogue"), "j_cut": ("before",)}
            track.fields(
                optional=(
                    "file",
                    "asset",
                    "preview_candidate",
                    "volume",
                    "fade_in",
                    "fade_out",
                    *settings[name],
                )
            )
            if ("file" in track.value) == ("asset" in track.value):
                track.fail("Specify exactly one audio source with file or asset.")
            if "file" in track.value:
                if "preview_candidate" in track.value:
                    track["preview_candidate"].fail("Temporary audio needs an audio asset.")
                track["file"].text()
                _source(project, assets, track["file"], picture=False)
            else:
                _source(project, assets, track, picture=False)
            if "dialogue" in track.value:
                dialogue = track["dialogue"].text()
                if not any(
                    item.get("id") == dialogue
                    for item in script.scenes[shot.scene].value.get("content", [])
                ):
                    track["dialogue"].fail("Unknown dialogue in this scene.")
                if (
                    "asset" in track.value
                    and assets[track.value["asset"]].value["kind"] != "speech"
                ):
                    track["asset"].fail("Dialogue requires a speech asset.")


def _settings(row: Field):
    if "inspection" in row.value:
        from .inspection import settings

        settings(row["inspection"])
    if "video_audio" in row.value:
        row["video_audio"].boolean()
    if "duration" in row.value:
        row["duration"].positive()
    if "description" in row.value:
        row["description"].text()
    if "motion" in row.value:
        motion = row["motion"]
        allowed = (
            "zoom_start",
            "zoom_min",
            "zoom_max",
            "zoom_speed",
            "anchor_x",
            "anchor_y",
            "move_x_start",
            "move_x_speed",
            "move_y_start",
            "move_y_speed",
        )
        motion.fields(optional=("keyframes", *allowed))
        if "keyframes" in motion.value:
            motion.fields(("keyframes",))
            for frame in motion["keyframes"].items():
                frame.fields(("time",), ("zoom", "x", "y", "anchor_x", "anchor_y"))
    if "shake" in row.value:
        row["shake"].fields(optional=("start", "duration", "strength", "fps", "seed"))
    if "l_cut" in row.value:
        row["l_cut"].fields(("duration",))
    for name in ("transition", "audio_transition"):
        if name in row.value:
            row[name].fields(("type",), ("duration",))


def load_shots(project: Project, script: Screenplay, catalog: Catalog) -> list[Shot]:
    seen = {}
    definitions = {}
    shots = []
    for shot in _expand(project):
        _links(project, script, catalog.assets, shot)
        _settings(shot.source)
        if shot.id in seen:
            first = seen[shot.id]
            shot.source["id"].fail(
                f"Duplicate shot ID “{shot.id}”, first in {first.file} · {first.key}."
            )
        seen[shot.id] = shot.source
        signature = {
            k: v
            for k, v in shot.source.value.items()
            if k not in ("start", "end", "duration", "occurrence", "speed")
        }
        if shot.definition in definitions:
            previous, original = definitions[shot.definition]
            if "occurrence" not in shot.source.value or "occurrence" not in previous.value:
                shot.source.fail("Repeated use requires unique occurrence IDs.")
            if signature != original:
                shot.source.fail("Inconsistent definition for the same shot ID.")
        definitions[shot.definition] = shot.source, signature
        shots.append(shot)
    for path, ref in project.direct.items():
        if candidate := catalog.registered(path):
            ref.fail(f"Registered candidate. Use asset “{candidate.asset}”.")
    return shots
