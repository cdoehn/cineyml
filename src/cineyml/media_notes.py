"""Source annotations. Positions never use the edit's time base."""

from fractions import Fraction

from .generation.references import links
from .project.data import Field, ProjectError
from .storage.connection import check_name

SCOPES = ("whole", "picture", "audio")
POSITIONS = ("frame", "frames", "timestamp", "timestamps", "range")
FIELDS = ("author", "category", "priority", "status", "scope", "tags", "references", "origin")


def _number(value, unit, field):
    if type(value) not in ((int,) if unit == "frames" else (int, float)) or value < 0:
        field.fail(f"Expected nonnegative {unit}. Frames must be integers.")
    return Fraction(str(value))


def position(note, source):
    """Return a unit and a half-open range or a set of exact points."""
    data = note.value
    kind = source["kind"]
    scope = data.get("scope", "whole")
    props = source.get("properties", {})
    if scope not in SCOPES:
        note.fail("Choose whole, picture or audio.")
    if scope == "picture" and kind not in ("image", "video"):
        note.fail("A picture note needs an image or video.")
    if scope == "audio" and not (
        kind == "audio" or kind == "video" and (props.get("channels") or props.get("audio_codec"))
    ):
        note.fail("An audio note needs a source with sound.")
    markers = [key for key in POSITIONS if key in data]
    if not markers:
        return None
    if len(markers) != 1 or kind not in ("video", "audio"):
        note.fail("Use one position field on a timed source.")
    key = markers[0]
    target = note[key]
    if key == "range":
        row = target.fields(("start", "end"), ("unit",))
        unit = row.get("unit", "seconds")
        if unit not in ("frames", "seconds"):
            target.fail("Choose frames or seconds.")
        points = [row["start"], row["end"]]
    else:
        unit = "frames" if key.startswith("frame") else "seconds"
        points = [item.value for item in target.items()] if key.endswith("s") else [target.value]
    if unit == "frames" and kind != "video":
        target.fail("Source frames require video.")
    values = tuple(_number(p, unit, target) for p in points)
    if not values or key == "range" and values[0] >= values[1]:
        target.fail("Expected at least one mark or a positive range.")
    duration = source.get("exact_duration") or props.get("duration")
    limit = source.get("frame_count") if unit == "frames" else duration
    if not limit and unit == "frames" and duration and source.get("frame_rate"):
        limit = Fraction(str(duration)) * Fraction(source["frame_rate"])
    if limit is None:
        target.fail("Missing source bounds. Refresh the media metadata.")
    end = Fraction(str(limit))
    outside = values[-1] > end if key == "range" else max(values) >= end
    if outside:
        target.fail("Position outside the original source.")
    return unit, key == "range", values


def at(note, source, unit, point):
    marks = position(note, source)
    if marks is None:
        if unit == "frames":
            limit = source.get("frame_count")
        else:
            limit = source.get("exact_duration") or source.get("properties", {}).get("duration")
        return not limit or point < Fraction(str(limit))
    basis, span, values = marks
    if unit != basis:
        if not source.get("frame_rate"):
            return False
        rate = Fraction(source["frame_rate"])
        point = point * rate if unit == "seconds" else point / rate
    return values[0] <= point < values[1] if span else point in values


def validate(catalog):
    doc = catalog.manifest
    if "media_origins" in doc.value:
        from .provenance import validate_origins

        validate_origins(catalog)
    if "media_notes" not in doc.value:
        return
    groups = doc["media_notes"]
    if not isinstance(groups.value, dict):
        groups.fail("Expected notes keyed by media ID.")
    for mid in groups.value:
        items = groups[mid].items()
        if mid not in catalog.project.dictionary:
            ids = [
                str(n.value["id"]) for n in items if isinstance(n.value, dict) and "id" in n.value
            ]
            groups[mid].fail(
                "Unknown note source for " + ", ".join(ids) + "." if ids else "Unknown note source."
            )
        seen = set()
        for item in items:
            data = item.fields(("id", "text"), (*FIELDS, *POSITIONS))
            key = item["id"].text()
            note = Field(data, item.file, f"{item.key} ({key})")
            try:
                check_name(key)
                if key in seen:
                    note.fail("Duplicate note ID on this source.")
                seen.add(key)
                for name in ("text", "author", "category", "priority"):
                    if name in data:
                        note[name].text()
                if data.get("status", "open") not in ("open", "resolved"):
                    note.fail("Choose open or resolved.")
                if "tags" in data:
                    for tag in note["tags"].items():
                        tag.text()
                if (
                    "origin" in data
                    and note["origin"].boolean()
                    and mid not in doc.value.get("media_origins", {})
                ):
                    note.fail("Attach a generation record first.")
                position(note, catalog.project.dictionary[mid])
                links(catalog, note)
            except ProjectError as exc:
                raise ProjectError(f"Media {mid}, note {key} — {exc}") from exc


def query(catalog, args):
    doc = catalog.manifest.value
    lookup = getattr(args, "target", None)
    mid = getattr(args, "media", None)
    for name in [lookup, mid]:
        if name and name not in catalog.project.dictionary:
            raise ProjectError(f"Unknown media ID {name}.")
    unit = point = None
    if args.frame is not None and args.time is not None:
        raise ProjectError("Choose --frame or --time.")
    if args.frame is not None or args.time is not None:
        unit = "frames" if args.frame is not None else "seconds"
        raw = args.frame if args.frame is not None else args.time
        try:
            point = Fraction(str(raw))
        except ValueError, ZeroDivisionError:
            raise ProjectError("Use a nonnegative source time.") from None
        if point < 0:
            raise ProjectError("Use a nonnegative source position.")
    for name, items in doc.get("media_notes", {}).items():
        if mid and mid != name:
            continue
        for data in items:
            row = {"scope": "whole", "status": "open", **data}
            if any(
                getattr(args, k) is not None and getattr(args, k) != row.get(k)
                for k in ("category", "scope", "status", "priority")
            ):
                continue
            if args.tag and args.tag not in row.get("tags", []):
                continue
            if args.text and args.text.casefold() not in row["text"].casefold():
                continue
            note = Field(row, "Note", row["id"])
            source = catalog.project.dictionary[name]
            if unit and (
                source["kind"] not in (("video",) if unit == "frames" else ("video", "audio"))
                or not at(note, source, unit, point)
            ):
                continue
            if lookup and not any(r["media"] == lookup for r in links(catalog, note)):
                continue
            yield dict(media=name, **row)
