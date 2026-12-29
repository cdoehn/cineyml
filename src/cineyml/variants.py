"""Output variations change the picture, never the underlying edit clock."""

import copy
from dataclasses import replace
from fractions import Fraction

from . import framing
from .project.data import Field, ProjectError
from .project.loader import check_id, open_project
from .project.paths import resolve
from .timecode import seconds

OVERRIDES = ("shots", "occurrences")
MARGINS = ("left", "top", "right", "bottom")


def mapping(ref):
    if not isinstance(ref.value, dict):
        ref.fail("Expected a mapping by ID.")
    for name in ref.value:
        check_id(Field(name, ref.file, ref.key))
        yield name, ref[name]


def source_settings(ref):
    data = ref.fields(
        optional=("asset", "media", "candidate", "start", "policy", "audio", "framing")
    )
    if ("asset" in data) == ("media" in data) or "candidate" in data and "asset" not in data:
        ref.fail("Use a media ID or an asset and optional candidate.")
    for key in ("asset", "media", "candidate"):
        if key in data:
            ref[key].text()
    if data.get("policy", "trim") not in ("trim", "hold"):
        ref.fail("Choose trim or hold.")
    if "audio" in data:
        ref["audio"].boolean()
    if "framing" in data:
        ref["framing"].fields(optional=framing.KEYS)
        framing.validate(ref["framing"])


def validate_choice(row):
    data = row.fields(optional=(*framing.KEYS, "mode", "source", "choices", "selected", "approved"))
    framing.validate(row)
    if "source" in data:
        source_settings(row["source"])
    if data.get("mode", "alternate") not in ("original", "alternate", "inherit"):
        row.fail("Choose original, alternate or inherit.")
    if "choices" in data:
        choices = row["choices"].items()
        if not choices or "source" in data:
            row.fail("Use a nonempty take history or a direct source.")
        for choice in choices:
            source_settings(choice)
    for k in ("selected", "approved"):
        if k in data and ("choices" not in data or row[k].positive(integer=True) > len(choices)):
            row.fail("Unknown alternate version.")


def configuration(project, outputs):
    doc = project.manifest
    if "variants" not in doc.value:
        if "default_variant" in doc.value:
            doc.fail("Declare variants first.")
        return
    variants = doc["variants"]
    if not isinstance(variants.value, dict):
        variants.fail("Expected named formats.")
    if "default_variant" in doc.value and doc["default_variant"].text() not in variants.value:
        doc.fail("Unknown default variant.")
    for name, row in mapping(variants):
        data = row.fields(
            ("canvas",),
            (
                "profile",
                "safe_area",
                "fit",
                "background",
                "overlays",
                "titles",
                "subtitles",
                *OVERRIDES,
            ),
        )
        row["canvas"].fields(("width", "height"))
        for k in ("width", "height"):
            n = row["canvas"][k].positive(integer=True)
            if n > 16384 or n % 2:
                row.fail("Use even canvas dimensions from 2 to 16384.")
        if "profile" in data and row["profile"].text() not in doc.value.get("encoding", {}).get(
            "profiles", {}
        ):
            row.fail("Unknown encoding profile.")
        framing.validate(row)
        if data.get("fit") == "contain" and "background" not in data:
            row.fail("Contain needs an RGB background.")
        if "safe_area" in data:
            margins = row["safe_area"].fields(optional=MARGINS)
            if any(type(n) not in (int, float) or not 0 <= n < 1 for n in margins.values()) or any(
                margins.get(a, 0) + margins.get(b, 0) >= 1
                for a, b in zip(MARGINS[:2], MARGINS[2:], strict=True)
            ):
                row.fail("Safe margins must leave a visible area.")
        for key in OVERRIDES:
            if key in data:
                for _, item in mapping(row[key]):
                    validate_choice(item)
        for group in ("titles", "subtitles", "overlays"):
            if group in data:
                for _, item in mapping(row[group]):
                    style = ("size", "color", "font", "x", "y")
                    if group == "overlays":
                        style = (
                            "x",
                            "y",
                            "width",
                            "height",
                            "mask",
                            "media",
                            "asset",
                            "opacity",
                            "anchor",
                        )
                    elif group == "titles":
                        style += ("text",)
                    item.fields(optional=(*style, "visible"))
                    if "visible" in item.value:
                        item["visible"].boolean()
    # Reserve film, preview, approval and subset namespaces across cuts before any write.
    paths = set()
    files = set()
    for path in outputs or {project.film}:
        for n in (None, *variants.value):
            p = path if n is None else path.with_suffix(f".{n}.mp4")
            for base in ("", ".approved"):
                for kind in ("", ".animatic"):
                    for end in ("", ".section", ".small", ".section.small"):
                        target = p.with_suffix(base + kind + end + ".mp4")
                        true = resolve(
                            project.root,
                            Field(str(target.relative_to(project.root)), doc.file, "variants"),
                        )
                        if true != target or true in paths:
                            variants.fail("Output collision between cuts or variants.")
                        paths.add(true)
                        if true.exists():
                            info = true.stat()
                            key = info.st_dev, info.st_ino
                            if key in files:
                                variants.fail("Two output targets identify the same file.")
                            files.add(key)


def activate(project, name=None):
    doc = project.manifest.value
    name = name or doc.get("default_variant")
    if name is None:
        return
    if name not in doc.get("variants", {}):
        raise ProjectError(f"VARIANT_UNKNOWN · Unknown variant “{name}”.")
    project.variant = name
    variant = doc["variants"][name]
    doc["render"].update(variant["canvas"])
    project.film = (
        project.film.with_suffix("").with_suffix(f".{name}.approved.mp4")
        if project.frozen
        else project.film.with_suffix(f".{name}.mp4")
    )
    project.preview = project.film.with_suffix(".animatic.mp4")


def preset(project):
    return project.manifest.value["variants"][project.variant] if project.variant else {}


def layout(project, group):
    data = preset(project)
    rows = project.layout if group == "overlays" else project.finish
    key = "video" if group == "overlays" else group
    entries = rows.value.get(key, []) if rows else []
    for name, patch in data.get(group, {}).items():
        if group == "subtitles":
            found = entries.get(name, []) if isinstance(entries, dict) else []
        else:
            found = [e for e in entries if isinstance(e, dict) and e.get("id") == name]
            if len(found) > 1:
                raise ProjectError(f"Ambiguous {group} ID {name}.")
        if not found:
            continue
        for entry in list(found):
            changes = copy.deepcopy(patch)
            if not changes.pop("visible", True):
                if group == "subtitles":
                    entries.pop(name, None)
                    break
                entries.remove(entry)
                continue
            if group == "overlays":
                from .storage.objects import media_fields

                if "media" in changes or "asset" in changes:
                    entry.pop("file", None)
                    entry.pop("asset", None)
                media_fields(changes)
                if "anchor" in changes:
                    anchor = changes.pop("anchor")
                    if anchor not in ("top_left", "top_right", "bottom_left", "bottom_right"):
                        raise ProjectError("Choose a safe-area corner anchor.")
                    margins = data.get("safe_area", {})
                    for axis, dim, near, far in [
                        ("x", "width", "left", "right"),
                        ("y", "height", "top", "bottom"),
                    ]:
                        length = data["canvas"][dim]
                        size = changes.get(dim, entry.get(dim, length))
                        offset = changes.get(axis, 0)
                        if type(size) is not int or type(offset) is not int:
                            raise ProjectError("Invalid overlay dimensions.")
                        changes[axis] = (
                            round(length * margins.get(near, 0)) + offset
                            if near in anchor
                            else round(length * (1 - margins.get(far, 0))) - size - offset
                        )
            entry.update(changes)


def targets(project, clips):
    """Reusable presets may target a shot in another cut. Reject actual dangling IDs."""
    from .timeline import _expand

    opts = preset(project)
    groups = (*OVERRIDES, "overlays", "titles", "subtitles")
    left = {k: set(opts.get(k, {})) for k in groups}

    def visit(p, shots):
        for shot in shots:
            left["shots"].discard(shot.definition)
            left["occurrences"].discard(shot.id)
        for key, rows, kind in [
            ("overlays", p.layout, "video"),
            ("titles", p.finish, "titles"),
            ("subtitles", p.finish, "subtitles"),
        ]:
            if rows and isinstance(rows.value, dict):
                for v in rows.value.get(kind, []) or []:
                    left[key].discard(v.get("id") if isinstance(v, dict) else v)

    visit(project, [c.shot for c in clips])
    if not project.frozen:
        for name in ("main", *project.manifest.value.get("cuts", {})):
            if name != project.cut_id and any(left.values()):
                other = open_project(str(project.root), name, proposed=project.proposed)
                visit(other, list(_expand(other)))
        for key, missing in left.items():
            if missing:
                raise ProjectError(f"VARIANT_STALE · Unknown {key} ID {min(missing)}.")


def effective(project, clip):
    data = preset(project)
    opts = dict(fit=data.get("fit", "cover"))
    if "background" in data:
        opts["background"] = data["background"]
    source = None
    origins = {"fit": "variant" if "fit" in data else "default", "source": "cut"}
    for kind, key in zip(OVERRIDES, (clip.shot.definition, clip.shot.id), strict=True):
        row = data.get(kind, {}).get(key, {})
        layer = f"{kind}.{key}"
        if "rect" in row or "focus" in row or row.get("fit") == "contain":
            for k in ("focus", "rect", "units"):
                opts.pop(k, None)
                origins.pop(k, None)
            opts["fit"] = "cover"
        for k in framing.KEYS:
            if k in row:
                opts[k] = row[k]
                origins[k] = layer
        if row.get("mode") == "inherit":
            continue
        selected = row.get("approved")
        if project.resolver.purpose != "film":
            selected = row.get("selected", selected)
        chosen = row["choices"][selected - 1] if selected else row.get("source")
        if row.get("mode") == "original":
            source = None
            origins["source"] = "cut"
        elif chosen:
            source = chosen
            origins["source"] = layer
    if source:
        opts = {k: data[k] for k in ("fit", "background") if k in data}
        local = source.get("framing", {})
        if "focus" in local or "rect" in local:
            opts["fit"] = "cover"
        opts.update(local)
        origins = {
            **{k: "variant" for k in opts},
            **{k: "alternate" for k in local},
            "source": origins["source"],
        }
    return source, opts, origins


def apply(project, clips):
    targets(project, clips)
    for group in ("overlays", "titles", "subtitles"):
        layout(project, group)
    out = []
    for base in clips:
        choice, opts, origins = effective(project, base)
        clip = base
        if choice:
            ref = Field(choice, "cineyml.yml", f"variants.{project.variant}.{clip.shot.id}")
            src = (
                ref["media"]
                if "media" in choice
                else Field(dict(asset=choice["asset"]), ref.file, ref.key)
            )
            alt = project.resolver.resolve(
                src, picture=True, preview=ref["candidate"] if "candidate" in choice else None
            )
            if alt.kind not in ("image", "video") or not alt.media:
                ref.fail("Expected a complete alternative image or video.")
            if project.resolver.purpose == "film" and alt.status == "preview":
                alt = replace(alt, status="approved")
            start = seconds(ref["start"], project.fps) if "start" in choice else Fraction()
            if alt.kind == "video":
                length = alt.media.exact_duration or Fraction(str(alt.media.duration or 0))
                if not 0 <= start < length or (
                    base.duration
                    and start + base.duration > length
                    and choice.get("policy") != "hold"
                ):
                    ref.fail("Short video. Select a longer source or use hold explicitly.")
            elif start:
                ref.fail("Only a video accepts start.")
            audio = choice.get("audio", False)
            if audio and not alt.media.properties.get("channels"):
                ref.fail("Alternative has no audio.")
            clip = replace(
                base,
                picture=alt,
                source_start=start,
                tempo=(),
                original=base,
                alternate_audio=audio,
            )
        if clip.picture.media:
            geometry = framing.geometry(clip.picture, preset(project)["canvas"], opts)
            geometry.update(
                mode="alternate" if choice else "original",
                origins=origins,
                options=opts,
                choice=choice,
            )
            clip = replace(clip, framing=geometry)
        out.append(clip)
    return out


def check_all(project, full=False, approve=False):
    from .cut import arrange
    from .sound import mix
    from .sources import resolve_clips

    for name in project.manifest.value.get("variants", {}):
        p = open_project(str(project.root), project.cut_id, proposed=project.proposed)
        p.metadata_only = p.portable and not full and not approve
        if approve:
            p.manifest.value["render"]["strict"] = True
        activate(p, name)
        clips, notes, _ = resolve_clips(
            p, "film" if approve else "validate", inspect_only=True, full=full
        )
        mix(arrange(p, clips, notes))
        if approve:
            project.inputs.update(p.inputs)
            project.bindings.update(p.bindings)
            project.sources.update(p.sources)
            project.metadata.update(p.metadata)
