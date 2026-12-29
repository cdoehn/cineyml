"""Film-owned visual studies. Provider subject bindings never consume these implicitly."""

import copy
import math
import re

from .generation.references import bible_entries, links
from .project.data import Field, ProjectError
from .storage.objects import record

FOUR = ["front", "right_profile", "back", "left_profile"]
SIDES = ("left", "right")
SOURCE = ("media", "asset", "candidate")
FIELDS = (
    "focus",
    "side",
    "panels",
    "views",
    "references",
    "height",
    "unit",
    "measured",
    "costume",
    "props",
    "landmarks",
    *SOURCE,
)
SLUG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")


def slug(ref):
    if not SLUG.fullmatch(ref.text()):
        ref.fail("Use a short identifier with letters, digits, hyphens or underscores.")
    return ref.value


def normalized(ref):
    if type(ref.value) not in (int, float) or not 0 <= ref.value <= 1:
        ref.fail("Use a fraction from zero to one.")
    return ref.value


def bounds(ref):
    if len(ref.items()) != 4:
        ref.fail("A rectangle needs x, y, width and height.")
    x, y, w, h = map(normalized, ref.items())
    if not w or not h or x + w > 1 or y + h > 1:
        ref.fail("Rectangle outside the composite.")


def _source(catalog, ref, draft=False):
    data = ref.value
    if "candidate" in data and "asset" not in data or "asset" in data and "media" in data:
        ref.fail("Choose a media ID or an image asset with an optional candidate.")
    if "media" in data:
        mid = ref["media"].text()
        row = record(catalog.project, mid)
        if catalog.project.verify_references:
            catalog.project.media_path(ref["media"])
        if row["kind"] != "image":
            ref.fail("Expected a sheet image.")
        return dict(media=mid, sha256=row["sha256"], approved=True)
    if "asset" not in data:
        return None
    aid = ref["asset"].text()
    asset = catalog.get_asset(aid).value
    if asset["kind"] != "image":
        ref.fail("Sheet assets must be images.")
    selected = asset.get("selection", {}).get("candidate")
    approved = asset.get("approval", {}).get("candidate")
    cid = (
        ref["candidate"].text()
        if "candidate" in data
        else (selected if draft and selected else approved)
    )
    src = dict(
        asset=aid,
        selected=selected,
        approved_candidate=approved,
        candidate=cid,
        pinned="candidate" in data,
    )
    if cid:
        cand = catalog.get_candidate(aid, Field(cid, ref.file, ref.key))
        if catalog.project.verify_references:
            cand.verify(full=True)
        src.update(
            media=cand.record.value["media"],
            sha256=cand.record.value["sha256"],
            approved=cid == approved,
        )
    return src


def _marks(row, focus):
    result = {}
    if "landmarks" in row.value:
        ref = row["landmarks"]
        allowed = (
            ("head", "sole", "ground")
            if focus == "full_body"
            else ("crown", "eyes", "chin", "neck", "hairline")
            if focus == "face"
            else ()
        )
        ref.fields(optional=allowed)
        for k in ref.value:
            result[k] = normalized(ref[k])
        for a, b in (("head", "sole"), ("crown", "chin")):
            if a in result and b in result and result[a] >= result[b]:
                ref.fail("Top landmark must be above the bottom landmark.")
    return result


def definition(catalog, row, entries, draft=False):
    data = row.fields(("id",), FIELDS)
    name = slug(row["id"])
    focus = slug(row["focus"]) if "focus" in data else "full_body"
    if "side" in data and row["side"].text() not in SIDES:
        row.fail("Choose anatomical left or right.")
    if "height" in data:
        if focus != "full_body" or "unit" not in data:
            row.fail("Use height with a unit on a full_body sheet.")
        row["height"].positive()
    if "unit" in data and row["unit"].text() not in ("mm", "cm", "m", "in", "ft"):
        row.fail("Unknown length unit.")
    if "measured" in data:
        row["measured"].boolean()
    for item in ([row["costume"]] if "costume" in data else []) + (
        row["props"].items() if "props" in data else []
    ):
        item.fields(("entry",), ("state", "side", "ratio", "measured"))
        entry = entries.get(item["entry"].text())
        if not entry or entry.value["kind"] != (
            "costume" if item.key.endswith("costume") else "prop"
        ):
            item.fail("Unknown costume or prop.")
        if "state" in item.value and item["state"].text() not in entry.value.get("states", {}):
            item.fail("Unknown equipment state.")
        if "side" in item.value and item["side"].text() not in SIDES:
            item.fail("Unknown equipment side.")
        if "ratio" in item.value:
            item["ratio"].positive()
        if "measured" in item.value:
            item["measured"].boolean()
    source = _source(catalog, row, draft)
    panels = [slug(r) for r in row["panels"].items()] if "panels" in data else []
    if not isinstance(data.get("views", {}), dict):
        row.fail("Use named views.")
    if not panels:
        panels = FOUR.copy() if focus in ("face", "full_body") else list(data.get("views", {}))
    if len(panels) != len(set(panels)) or not panels:
        row.fail("Use unique named panels.")
    if set(data.get("views", {})) - set(panels):
        if "panels" in data:
            row.fail("List every named view in panels.")
        panels.extend(k for k in data["views"] if k not in panels)
    views = {}
    marks = _marks(row, focus)
    for key in panels:
        slug(Field(key, row.file, row.key))
        view = row["views"][key] if key in data.get("views", {}) else Field({}, row.file)
        detail = view.fields(
            optional=(*SOURCE, "rect", "facing", "side", "references", "landmarks", "description")
        )
        if "side" in detail and view["side"].text() not in SIDES:
            view.fail("Unknown anatomical side.")
        for k in ("description", "facing"):
            if k in detail:
                view[k].text()
        if "rect" in detail:
            bounds(view["rect"])
        own = _source(catalog, view, draft)
        src = own if own is not None else source
        views[key] = dict(
            name=key,
            source=src,
            composite=own is None,
            rect=detail.get("rect") if own is None else None,
            references=links(catalog, view, verify=catalog.project.verify_references),
            landmarks={**marks, **_marks(view, focus)},
            **{k: detail[k] for k in ("description", "side", "facing") if k in detail},
        )
    return dict(
        id=name,
        focus=focus,
        panels=panels,
        views=views,
        source=source,
        missing=[k for k, v in views.items() if not (v["source"] or {}).get("media")],
        references=links(catalog, row, verify=catalog.project.verify_references),
        **{
            k: data[k]
            for k in ("side", "height", "unit", "measured", "costume", "props")
            if k in data
        },
    )


def revisions(row):
    """Inline definitions are the baseline. Sheet edits retain immutable numbered versions."""
    data = row.fields(("id",), (*FIELDS, "revisions", "selected", "approved"))
    if "revisions" not in data:
        if "selected" in data or "approved" in data:
            row.fail("Missing sheet revisions.")
        return {1: data}, 1, 1
    if set(data) & set(FIELDS):
        row.fail("Keep sheet data inside the revisions list.")
    versions = {}
    for rev in row["revisions"].items():
        rev.fields(("revision",), FIELDS)
        number = rev["revision"].positive(integer=True)
        if number in versions:
            rev.fail("Duplicate sheet revision.")
        versions[number] = dict(
            id=slug(row["id"]), **{k: v for k, v in rev.value.items() if k != "revision"}
        )
    for key in ("approved", "selected"):
        if key in data and row[key].positive(integer=True) not in versions:
            row.fail("Unknown sheet revision.")
    if not versions:
        row.fail("Add a sheet revision.")
    return versions, data.get("selected", max(versions)), data.get("approved")


def collect(
    catalog,
    entry,
    state=None,
    *,
    draft=False,
    revision=None,
    only=None,
    history=False,
    entries=None,
):
    if state is not None and state not in entry.value.get("states", {}):
        entry.fail("Unknown character state.")
    records = {}
    for origin in [None, state] if state else [None]:
        row = entry["states"][origin] if origin else entry
        if "character_sheets" not in row.value:
            continue
        if entry.value.get("kind") != "character" or not catalog.project.portable:
            row.fail("Character sheets need a character in format 2.0.")
        seen = set()
        for ref in row["character_sheets"].items():
            ref.fields(("id",), (*FIELDS, "revisions", "selected", "approved"))
            key = slug(ref["id"])
            if key in seen:
                ref.fail("Duplicate character sheet ID.")
            seen.add(key)
            records[key] = (origin, ref)
    result = []
    if only and only not in records:
        entry.fail("Unknown character sheet.")
    for key, (origin, ref) in records.items():
        if only and key != only:
            continue
        if entries is None:
            entries = bible_entries(catalog.project)
        versions, selected, approved = revisions(ref)
        choice = revision if revision is not None else selected if draft else approved
        if choice and choice not in versions:
            ref.fail("Unknown sheet revision.")
        details = {
            n: definition(catalog, Field(data, ref.file, ref.key), entries, draft and n == choice)
            for n, data in versions.items()
        }
        active = copy.deepcopy(details[choice or selected])
        if not choice:
            active.update(
                views={
                    k: dict(name=k, source=None, references=[], landmarks={})
                    for k in active["panels"]
                },
                missing=active["panels"],
                source=None,
                references=[],
            )
        active.update(
            entry=entry.value["id"],
            state=origin,
            revision=choice,
            selected=selected,
            approved=approved,
            draft=bool(
                choice
                and (
                    choice != approved
                    or draft
                    and any(
                        (v["source"] or {}).get("selected") and not v["source"].get("approved")
                        for v in active["views"].values()
                    )
                )
            ),
            revisions=list(versions),
        )
        if history:
            active["history"] = details
        result.append(active)
    return result


def narrow(sheet, view):
    if not view:
        return sheet
    if view not in sheet["views"]:
        raise ProjectError("Unknown view. Choose a declared panel.")
    item = sheet["views"][view]
    return {
        **sheet,
        "views": {view: item},
        "source": item["source"],
        "panels": [view],
        "references": [],
        "missing": [view] if view in sheet["missing"] else [],
    }


def prompt_refs(catalog, entry, link, verify):
    data = link.value
    if "revision" in data:
        link["revision"].positive(integer=True)
    sheet = collect(
        catalog, entry, data.get("state"), only=link["sheet"].text(), revision=data.get("revision")
    )[0]
    isolated = "view" in data and len(sheet["views"]) > 1
    sheet = narrow(sheet, link["view"].text() if "view" in data else None)
    if sheet["missing"]:
        link.fail("Missing approved sheet views: " + ", ".join(sheet["missing"]))
    result = []
    for name, panel in sheet["views"].items():
        if isolated and panel["composite"] and not panel["rect"]:
            link.fail("Add a panel rect to isolate this composite view.")
        src = panel["source"]
        item = Field({"references": [dict(kind="image", media=src["media"])]}, link.file)
        resolved = links(catalog, item, verify=verify)[0]
        result.append(
            dict(
                **resolved,
                sheet=sheet["id"],
                view=name,
                revision=sheet["revision"],
                rect=panel["rect"],
                sheet_state=sheet["state"],
            )
        )
    return result


def check(sheet, four, tolerance):
    if not math.isfinite(tolerance) or not 0 <= tolerance <= 1:
        raise ProjectError("Choose a tolerance between 0 and 1.")
    missing = list(sheet["missing"])
    if four and sheet["focus"] in ("face", "full_body"):
        missing.extend(k for k in FOUR if k not in sheet["panels"])
    a, b = ("head", "sole") if sheet["focus"] == "full_body" else ("crown", "chin")
    lengths = {
        k: m[b] - m[a] for k, v in sheet["views"].items() if a in (m := v["landmarks"]) and b in m
    }
    scale = "unknown"
    if len(lengths) > 1:
        scale = (
            "consistent"
            if max(lengths.values()) / min(lengths.values()) - 1 <= tolerance
            else "outside_tolerance"
        )
    return dict(
        complete=not missing, missing=missing, scale=scale, ratios=lengths, tolerance=tolerance
    )
