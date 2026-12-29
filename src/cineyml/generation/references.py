"""Ordered, local research material, entirely separate from provider inputs."""

from ..assets import Catalog
from ..media import count_frames, probe
from ..project.data import ProjectError
from ..project.paths import resolve
from ..timecode import frames


def validate_references(project, prompts):
    if project.portable:
        catalog = Catalog(project)
        for name, prompt in prompts.items():
            try:
                expand_prompt(catalog, prompt, project.verify_references)
            except ProjectError as exc:
                raise ProjectError(f"Prompt {name} — {exc}") from exc
        return
    catalog = None
    cache = {}
    counts = {}
    for name, prompt in prompts.items():
        if "references" not in prompt.value:
            continue
        for index, ref in enumerate(prompt["references"].items()):
            try:
                data = ref.fields(
                    ("kind",), ("file", "asset", "candidate", "purpose", "frame", "timecode")
                )
                kind = ref["kind"].text()
                if kind not in {"image", "video", "audio", "file", "frame"}:
                    ref.fail("Expected image, video, audio, file or frame.")
                if ("file" in data) == ("asset" in data) or (
                    "candidate" in data and "asset" not in data
                ):
                    ref.fail("Supply one file or one asset, with an optional candidate for assets.")
                if "purpose" in data:
                    ref["purpose"].text()
                selectors = set(data) & {"frame", "timecode"}
                if len(selectors) != int(kind == "frame"):
                    ref.fail(
                        "Only a frame reference requires exactly one frame number or timecode."
                    )
                if "asset" in data:
                    catalog = catalog or Catalog(project)
                    asset = catalog.get_asset(ref["asset"].text())
                    if "candidate" in data:
                        key = ref["candidate"]
                    elif "approval" in asset.value:
                        key = asset["approval"]["candidate"]
                    else:
                        ref.fail("Specify a candidate for an asset without approval.")
                    candidate = catalog.get_candidate(data["asset"], key)
                    path = candidate.path
                    if path not in cache:
                        cache[path] = candidate.verify()
                else:
                    path = resolve(project.root, ref["file"])
                    if not path.is_file():
                        ref.fail("Reference file is missing.")
                    if kind == "file":
                        continue
                    project.sources.add(path.relative_to(project.root))
                if kind == "file":
                    continue
                if path not in cache:
                    cache[path] = probe(path)
                media = cache[path]
                if media.kind != ("video" if kind == "frame" else kind):
                    ref.fail("Reference media type mismatch.")
                if kind == "frame":
                    key = next(iter(selectors))
                    if (key == "frame" and type(data[key]) is not int) or (
                        key == "timecode" and not isinstance(data[key], str)
                    ):
                        ref.fail("Use a zero-based integer frame or HH:MM:SS:FF timecode.")
                    if not media.frame_rate and key == "timecode":
                        ref.fail("No video frame rate.")
                    pos = frames(ref[key], media.frame_rate)
                    if path not in counts:
                        counts[path] = media.frame_count or count_frames(path)
                    if pos >= counts[path]:
                        ref[key].fail("Frame outside the video.")
            except (ProjectError, OSError) as exc:
                raise ProjectError(f"Prompt “{name}”, reference [{index}] — {exc}") from exc


def bible_entries(project):
    if "bible" not in project.manifest.value["files"]:
        return {}
    doc = project.document(project.file("bible"))
    result = {}
    if "entries" in doc.value:
        for item in doc["entries"].items():
            entry = project.document(item) if isinstance(item.value, str) else item
            name = entry["id"].text()
            if name in result:
                entry.fail("Duplicate bible ID.")
            result[name] = entry
    return result


def links(catalog, row, *, bible=False, style=None, verify=False):
    """Expand a list without losing repeated links or reading unrelated media."""
    project = catalog.project
    if "references" not in row.value:
        return []
    result = []
    for index, ref in enumerate(row["references"].items()):
        data = ref.fields(
            ("kind",), ("media", "asset", "candidate", "purpose", "frame", "timecode")
        )
        kind = ref["kind"].text()
        if kind not in ("image", "video", "frame", "audio", "sound", "speech", "music", "file"):
            ref.fail("Invalid reference kind.")
        if "purpose" in data:
            ref["purpose"].text()
        if style and kind not in (
            ("image", "video", "frame")
            if style == "visual_style"
            else ("audio", "sound", "speech", "music")
        ):
            ref.fail("Incompatible style reference.")
        if (
            ("media" in data) == ("asset" in data)
            or "candidate" in data
            and "asset" not in data
            or kind == "file"
            and "media" not in data
        ):
            ref.fail("Specify a media ID or an asset. Attachments require media.")
        selectors = set(data) & {"frame", "timecode"}
        if len(selectors) != int(kind == "frame"):
            ref.fail("Only a frame requires one source frame or timecode.")
        out = {**data, "source_index": index}
        if "asset" in data:
            name = ref["asset"].text()
            if name not in catalog.assets:
                ref.fail(f"Unknown reference asset {name}.")
            asset = catalog.assets[name]
            approved = asset.value.get("approval", {}).get("candidate")
            cid = ref["candidate"].text() if "candidate" in data else approved
            if not cid or bible and approved != cid:
                ref.fail(f"Reference “{name}” is not approved.")
            from ..project.data import Field

            candidate = catalog.get_candidate(name, Field(cid, ref.file, ref.key))
            mid = candidate.record.value.get("media")
            if kind in ("music", "speech", "sound") and candidate.kind != kind:
                ref.fail("Wrong reference asset kind.")
            out.update(candidate=cid, approved=cid == approved)
        else:
            mid = ref["media"].text()
        from ..storage.objects import cached, record

        try:
            rec = record(project, mid)
        except ProjectError as exc:
            ref.fail(str(exc))
        expected = (
            "video"
            if kind == "frame"
            else "audio"
            if kind in ("music", "speech", "sound")
            else kind
        )
        if kind != "file" and rec["kind"] != expected:
            ref.fail("Reference media type mismatch.")
        out.update(media=mid, sha256=rec["sha256"], availability="unverified")
        if "frame" in data and (type(data["frame"]) is not int or data["frame"] < 0):
            ref.fail("Use a zero-based integer frame.")
        if "timecode" in data:
            import re

            if not re.fullmatch(r"\d{2}:\d{2}:\d{2}:\d{2}", ref["timecode"].text()):
                ref.fail("Use HH:MM:SS:FF.")
        if selectors and rec.get("frame_rate") and rec.get("frame_count"):
            from fractions import Fraction

            n = frames(ref[next(iter(selectors))], Fraction(rec["frame_rate"]))
            if not 0 <= n < rec["frame_count"]:
                ref.fail("Frame outside the video.")
            out["source_frame"] = n
        if verify:
            try:
                path = cached(project, mid)
                if kind != "file":
                    info = probe(path)
                    if info.kind != expected:
                        ref.fail("Reference media type mismatch.")
                    if selectors:
                        if "timecode" in data and not info.frame_rate:
                            ref.fail("No source frame rate.")
                        n = frames(ref[next(iter(selectors))], info.frame_rate)
                        if n < 0 or n >= (info.frame_count or count_frames(path)):
                            ref.fail("Frame outside the video.")
                        out["source_frame"] = n
                out["availability"] = "verified"
                out["verified_sha256"] = rec["sha256"]
            except ProjectError as exc:
                ref.fail(str(exc))
        result.append(out)
    return result


def expand_prompt(catalog, prompt, verify=False):
    return expanded(catalog, prompt, verify, prompt=True)


def expanded(catalog, owner, verify=False, *, prompt=False):
    """Expand one level in place, keeping group identity and descriptive-only links."""
    from ..project.data import Field

    if "references" not in owner.value:
        return []
    result = []
    entries = None
    for i, link in enumerate(owner["references"].items()):
        position = {"prompt_index" if prompt else "reference_index": i}
        if not isinstance(link.value, dict) or link.value.get("kind") != "bible":
            item = Field({"references": [link.value]}, link.file, link.key)
            result.extend(
                dict(r, **position, source_index=i) for r in links(catalog, item, verify=verify)
            )
            continue
        data = link.fields(("kind", "entry"), ("state", "purpose", "sheet", "view", "revision"))
        entries = entries if entries is not None else bible_entries(catalog.project)
        name = link["entry"].text()
        if name not in entries:
            link.fail(f"Unknown bible entry {name}.")
        entry = entries[name]
        context = dict(
            entry=name,
            entry_kind=entry["kind"].text(),
            entry_description=entry["description"].text(),
            group_purpose=link["purpose"].text() if "purpose" in data else None,
            **position,
        )
        state = None
        if "state" in data:
            key = link["state"].text()
            if key not in entry.value.get("states", {}):
                link.fail(f"Unknown state {key} for {name}.")
            state = entry["states"][key]
            context.update(selected_state=key, state_description=state.value.get("description"))
        if "sheet" in data:
            from ..sheets import prompt_refs

            result.extend(dict(r, **context) for r in prompt_refs(catalog, entry, link, verify))
            continue
        if "view" in data or "revision" in data:
            link.fail("A view or revision needs a sheet.")
        start = len(result)
        result.extend(dict(r, **context) for r in links(catalog, entry, bible=True, verify=verify))
        if state is not None:
            context.update(state=key)
            result.extend(
                dict(r, **context) for r in links(catalog, state, bible=True, verify=verify)
            )
        if len(result) == start:
            result.append(dict(kind="bible", source_index=i, **context))
    return result


def owners(project):
    doc = project.document(project.file("screenplay"))
    result = {("film", None): doc["screenplay"]}
    for kind in ("act", "sequence", "scene"):
        if kind + "s" not in doc.value:
            continue
        for row in doc[kind + "s"].items():
            result[kind, row["id"].text()] = row
            if "beats" in row.value:
                for beat in row["beats"].items():
                    result["beat", beat["id"].text()] = beat
    return result


def story(catalog, kind, row, *, ancestors=False, verify=False, table=None):
    table = table if table is not None else owners(catalog.project)
    chain = []
    if ancestors and kind != "film":
        chain.append(("film", table["film", None]))
        scene = row if kind == "scene" else table.get(("scene", row.value.get("scene")))
        if kind == "beat":
            scene = next(
                (
                    v
                    for (k, _), v in table.items()
                    if k == "scene"
                    and any(b["id"] == row.value["id"] for b in v.value.get("beats", []))
                ),
                None,
            )
        seq = (
            row
            if kind == "sequence"
            else table.get(("sequence", scene.value.get("sequence")))
            if scene
            else None
        )
        parent = seq or scene
        if parent and "act" in parent.value:
            chain.append(("act", table["act", parent.value["act"]]))
        if seq and kind != "sequence":
            chain.append(("sequence", seq))
        if scene and kind != "scene":
            chain.append(("scene", scene))
        if kind == "shot":
            for beat in row.value.get("beats", []):
                chain.append(("beat", table["beat", beat]))
    chain.append((kind, row))
    return [
        dict(
            ref,
            owner_level=level,
            owner_id=source.value.get("occurrence", source.value.get("id")),
            owner_file=source.file,
        )
        for level, source in chain
        for ref in expanded(catalog, source, verify=verify)
    ]
