"""Für Prüfung, Storyboard und beide Ausgaben dieselben Quellen und Zeitbereiche ableiten."""

from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Literal

from .assets import Catalog
from .direction import Bible, Direction
from .media import Media, fingerprint, probe
from .project.data import Field, ProjectError
from .project.loader import Project
from .screenplay import read_screenplay
from .timeline import Shot, load_shots

Purpose = Literal["validate", "storyboard", "film", "animatic"]


@dataclass(frozen=True)
class Source:
    kind: str
    status: str
    asset: str | None = None
    candidate: str | None = None
    path: Path | None = None
    sha256: str | None = None
    media: Media | None = None
    media_id: str | None = None


@dataclass(frozen=True)
class Sound:
    group: str
    settings: Field
    source: Source


@dataclass(frozen=True)
class Clip:
    shot: Shot
    picture: Source
    description: str
    source_start: Fraction
    duration: Fraction | None
    sounds: tuple[Sound, ...]
    direction: Direction | None = None
    tempo: tuple = ()
    original: "Clip | None" = None
    alternate_audio: bool = False
    framing: dict | None = None

    @property
    def source_length(self):
        return self.tempo[-1].end - self.source_start if self.tempo else self.duration


def number(row: Field, key: str, default=0, *, negative=False) -> Fraction:
    if key not in row.value:
        return Fraction(default)
    value = row[key].value
    if type(value) not in (int, float, Decimal, Fraction):
        row[key].fail("Expected a number.")
    result = Fraction(str(value))
    if not negative and result < 0:
        row[key].fail("Negative values are not allowed.")
    return result


def _range(shot: Shot, source: Source, purpose: Purpose):
    row = shot.source
    duration = number(row, "duration") if "duration" in row.value else None
    start = number(row, "start")
    end = number(row, "end") if "end" in row.value else None
    if source.kind == "image":
        if "start" in row.value or end is not None or row.value.get("video_audio"):
            row.fail("Start, end and video audio are only valid for videos.")
        return Fraction(0), duration or Fraction(5)
    if source.media:
        if row.value.get("video_audio") and not source.media.properties.get("channels"):
            row["video_audio"].fail("Video has no audio track.")
        if source.media.duration is None:
            row["source"].fail("Cannot determine video duration.")
        length = source.media.exact_duration or Fraction(str(source.media.duration))
        if start >= length or (end is not None and end > length):
            row.fail("Selected range is outside the video.")
        if end is None:
            end = length
    if end is not None:
        if start >= end:
            row["end"].fail("Video end must follow start.")
        if "end" in row.value and duration and duration != end - start:
            row.fail("Duration and edit boundaries conflict.")
        if duration and duration > end - start:
            row["duration"].fail("Duration exceeds selected video interval.")
        duration = duration or end - start
    if duration is None and purpose != "storyboard":
        row.fail("Unknown duration. Add duration or a bounded video interval.")
    return start, duration


class Resolver:
    def __init__(self, catalog: Catalog, purpose: Purpose):
        self.catalog = catalog
        self.project = catalog.project
        self.purpose = purpose
        self.warnings = []
        self.cache = {}

    def resolve(self, ref: Field, *, picture: bool, preview: Field | None = None) -> Source:
        if isinstance(ref.value, dict) and "file" in ref.value:
            ref = ref["file"]
        if isinstance(ref.value, str):
            if preview:
                preview.fail("Preview needs a visual asset.")
            path = self.project.media_path(ref)
            if self.project.reporting and not path.is_file():
                return Source(
                    (
                        "image"
                        if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                        else "video"
                    )
                    if picture
                    else "sound",
                    "missing",
                    path=path,
                )
            if path not in self.cache:
                try:
                    if self.project.metadata_only:
                        from .storage.objects import details

                        media = details(self.project, ref.text())
                    else:
                        media = probe(path)
                    self.cache[path] = Source(
                        media.kind,
                        "direct",
                        path=path,
                        sha256=path.stem if self.project.portable else fingerprint(path)[1],
                        media=media,
                    )
                except (ProjectError, OSError) as exc:
                    ref.fail(f"“{ref.value}” is not readable media. {exc}")
            source = self.cache[path]
            self.project.bind(path, source.sha256, ref.text())
            if (source.kind in ("image", "video")) != picture:
                ref.fail(f"“{ref.value}” has the wrong media type.")
            return replace(source, media_id=ref.text()) if self.project.portable else source
        name = ref["asset"].text()
        asset = self.catalog.get_asset(name)
        kind = asset["kind"].text()
        if preview:
            if picture and kind not in {"image", "video"}:
                preview.fail("Preview candidates require image or video assets.")
            candidate = self.catalog.get_candidate(name, preview)
        elif "approval" in asset.value:
            candidate = self.catalog.get_candidate(name, asset["approval"]["candidate"])
        else:
            status = "open"
            if self.purpose in {"film", "animatic"}:
                reason = f"Asset “{name}” is not approved."
                if "selection" in asset.value:
                    reason += f" Selection “{asset.value['selection']['candidate']}” has no effect."
                if self.project.manifest.value["render"]["strict"]:
                    ref.fail(reason)
                status = "black" if picture else "silent"
                self.warnings.append(
                    reason + (" Using black frames." if picture else " Using silence.")
                )
            return Source(kind, status, asset=name)
        status = "preview" if preview else "approved"
        if self.project.reporting and not self.project.portable and not candidate.path.is_file():
            return Source(kind, "missing", name, candidate.id, candidate.path)
        key = (candidate.id, status)
        if key not in self.cache:
            media = candidate.verify(full=preview is not None or self.purpose != "validate")
            self.cache[key] = Source(
                kind,
                status,
                name,
                candidate.id,
                candidate.path,
                candidate.record.value["sha256"],
                media,
                candidate.record.value.get("media"),
            )
        self.project.bind(
            candidate.path, self.cache[key].sha256, candidate.record.value.get("media")
        )
        return self.cache[key]

    def clip(self, shot: Shot, direction: Direction) -> Clip:
        row = shot.source
        preview = None
        if (
            self.purpose != "film"
            and not self.project.reporting
            and "preview_candidate" in row.value
        ):
            preview = row["preview_candidate"]
        picture = self.resolve(row["source"], picture=True, preview=preview)
        description = row.value.get("description")
        if not description:
            description = (
                self.catalog.get_asset(picture.asset).value["description"]
                if picture.asset
                else Path(row.value["source"]).name
            )
        from .tempo import frame_mapping, mapping

        if "frame_map" in row.value:
            tempo = frame_mapping(row, picture, self.project.fps)
            start, duration = tempo[0].start, tempo[-1].stop
        else:
            start, duration = _range(shot, picture, self.purpose)
            tempo = mapping(row, start, duration, self.project.fps, picture.kind)
        sounds = []
        for group in ("ambience", "sfx", "j_cut"):
            if group not in row.value:
                continue
            for track in [row[group]] if group == "j_cut" else row[group].items():
                for key in ("at", "before", "volume", "fade_in", "fade_out"):
                    if key in track.value:
                        number(track, key)
                if "loop" in track.value:
                    track["loop"].boolean()
                draft = None
                if (
                    "preview_candidate" in track.value
                    and self.purpose != "film"
                    and not self.project.reporting
                ):
                    draft = track["preview_candidate"]
                    if self.purpose == "animatic":
                        self.warnings.append(
                            f"{shot.id} · Temporary audio for {track.value['asset']} · {draft.text()}"
                        )
                sounds.append(
                    Sound(group, track, self.resolve(track, picture=False, preview=draft))
                )
        if "l_cut" in row.value:
            number(row["l_cut"], "duration")
        return Clip(
            shot,
            picture,
            description,
            start,
            tempo[-1].stop if tempo else duration,
            tuple(sounds),
            direction,
            tempo,
        )


def resolve_clips(project: Project, purpose: Purpose, *, full=False, inspect_only=False):
    project.verify_references = full
    script = read_screenplay(project)
    catalog = Catalog(project)
    resolver = Resolver(catalog, purpose)
    project.resolver = resolver
    shots = load_shots(project, script, catalog)
    if purpose == "validate" and not inspect_only:
        resolver.warnings.extend(catalog.validate(full=full))
    if not shots and purpose in {"film", "animatic"}:
        raise ProjectError("The timeline is empty. Add at least one shot before rendering.")
    if project.portable:
        from .generation.references import expanded, owners

        for owner in [*owners(project).values(), *(s.source for s in shots)]:
            if "references" in owner.value:
                expanded(catalog, owner, verify=full)
    bible = Bible(script, catalog)
    clips = [resolver.clip(shot, bible.for_shot(shot)) for shot in shots]
    if project.variant:
        from .variants import apply

        clips = apply(project, clips)
    return clips, resolver.warnings, len(script.scenes)
