"""Portable records of generation inputs. Only the inputs used by an order belong here."""

import re
from fractions import Fraction

from .generation.adapters import protected
from .project.data import Field, ProjectError
from .storage.connection import check_name
from .timecode import frames

TEXT = (
    "prompt_id",
    "prompt",
    "negative_text",
    "effective_text",
    "provider",
    "model",
    "run_id",
    "operation",
    "version",
)
INPUT_FIELDS = (
    "kind",
    "role",
    "purpose",
    "frame",
    "timecode",
    "start",
    "end",
    "rect",
    "sheet",
    "revision",
    "view",
    "asset",
    "candidate",
)
UNSAFE = re.compile(
    r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|(?:^|[\s=\"'(])(?:[a-z]:[\\/]|\\\\|~?/[\w.]|\.\.?[\\/])"
    r"|(?:password|credential|secret|signature|api[_-]?key|token|authorization)\s*[=:]"
    r"|\bbearer\s+\S+|\bsk-[a-zA-Z0-9_-]{12,})"
)
SECRET_KEY = re.compile(r"(?i)secret|token|auth|password|credential|key$|url|path|cookie|signature")


def clean(value):
    if isinstance(value, dict):
        return all(
            not SECRET_KEY.search(key) and clean(key) and clean(item) for key, item in value.items()
        )
    if isinstance(value, list):
        return all(clean(item) for item in value)
    return not isinstance(value, str) or not UNSAFE.search(value) and protected(value) == value


def _reference(data, dictionary):
    row = data.fields(("media",), ("sha256", *INPUT_FIELDS))
    mid = check_name(data["media"].text())
    for name in ("role", "purpose", "sheet", "view", "kind", "asset", "candidate"):
        if name in row:
            data[name].text()
    if "sha256" in row and not re.fullmatch("[a-f0-9]{64}", data["sha256"].text()):
        data.fail("Expected a SHA-256 digest.")
    if "revision" in row:
        data["revision"].positive(integer=True)
    if "rect" in row:
        rect = row["rect"]
        if isinstance(rect, dict):
            data["rect"].fields(("x", "y", "width", "height"))
            rect = [rect[k] for k in ("x", "y", "width", "height")]
        from .sheets import bounds

        bounds(Field(rect, data.file, data.key + ".rect"))
    source = dictionary.get(mid)
    if "frame" in row and "timecode" in row:
        data.fail("Choose a frame or timecode.")
    if "frame" in row and (type(row["frame"]) is not int or row["frame"] < 0):
        data.fail("Invalid source frame.")
    if "timecode" in row and not re.fullmatch(
        r"\d{2,6}:[0-5]\d:[0-5]\d:\d{2,6}", data["timecode"].text()
    ):
        data.fail("Invalid source timecode.")
    if "start" in row or "end" in row:
        if (
            not all(type(row.get(k)) in (int, float) for k in ("start", "end"))
            or not 0 <= row["start"] < row["end"]
        ):
            data.fail("Use a positive input range in seconds.")
    if not source:
        return
    if row.get("sha256", source["sha256"]) != source["sha256"]:
        data.fail("Generation input digest differs from the media dictionary.")
    if "kind" in row and row["kind"] not in (source["kind"], "file", "frame"):
        data.fail("Incompatible generation input kind.")
    if "rect" in row and source["kind"] not in ("image", "video"):
        data.fail("A crop needs an image or video.")
    if "frame" in row or "timecode" in row or row.get("kind") == "frame":
        if source["kind"] != "video" or not ("frame" in row or "timecode" in row):
            data.fail("Expected a video frame.")
        n = row.get("frame")
        if n is None and source.get("frame_rate"):
            n = frames(data["timecode"], Fraction(source["frame_rate"]))
        if n is not None and source.get("frame_count") and n >= source["frame_count"]:
            data.fail("Frame outside the video.")
    duration = source.get("exact_duration") or source.get("properties", {}).get("duration")
    if "end" in row and (
        source["kind"] not in ("audio", "video")
        or duration
        and Fraction(str(row["end"])) > Fraction(str(duration))
    ):
        data.fail("Invalid input time range.")


def validate_origins(catalog):
    origins = catalog.manifest["media_origins"]
    if not isinstance(origins.value, dict):
        origins.fail("Expected generation records keyed by output media ID.")
    dictionary = catalog.project.dictionary
    for mid in origins.value:
        ref = origins[mid]
        row = ref.fields(
            ("source",), (*TEXT, "result_index", "settings", "inputs", "incomplete", "elements")
        )
        if mid not in dictionary or row["source"] not in ("manual", "recorded"):
            ref.fail("Expected an existing output and a manual or recorded generation.")
        if not clean(row):
            ref.fail("Remove credentials, URLs and local paths from the generation record.")
        for name in TEXT:
            if name in row:
                ref[name].text()
        if "incomplete" in row:
            ref["incomplete"].boolean()
        if "result_index" in row and (
            type(row["result_index"]) is not int or row["result_index"] < 0
        ):
            ref.fail("Expected a zero-based result index.")
        if "settings" in row and not isinstance(row["settings"], dict):
            ref.fail("Expected generation settings.")
        if "elements" in row:
            for element in ref["elements"].items():
                element.text()
        if "inputs" in row:
            for item in ref["inputs"].items():
                _reference(item, dictionary)


def manual(catalog, data):
    if "source" in data or not data:
        raise ProjectError("Supply generation fields. The source is set automatically.")
    record = dict(data, source="manual")
    for item in Field(data, "Generation")["inputs"].items() if "inputs" in data else []:
        _reference(item, catalog.project.dictionary)
        src = catalog.project.dictionary.get(item.value["media"])
        if src:
            item.value["sha256"] = src["sha256"]
            item.value.setdefault("kind", src["kind"])
    return record


def from_run(catalog, mid, run_id):
    """Match the actual saved result, even if a different candidate now plays."""
    from .generation.ledger import Ledger

    run = Ledger(catalog.project).load(run_id)
    for index, result in enumerate(run["results"]):
        if not isinstance(result, dict):
            continue
        cid = result.get("candidate")
        if not isinstance(cid, str) or cid not in run["candidates"]:
            continue
        candidate = catalog.candidates.get(cid)
        if candidate is None or candidate.asset != run["target_asset"]:
            continue
        record = candidate.record.value
        if (
            record.get("media") == mid
            and record.get("run") == run_id
            and result.get("sha256") == catalog.project.dictionary[mid]["sha256"]
        ):
            try:
                row = capture(run, result.get("result_index", index))
                if "result_index" not in result and run["errors"]:
                    # Historic partial runs list only the successful downloads.
                    del row["result_index"]
                    row["incomplete"] = True
                return row
            except KeyError, TypeError, AttributeError:
                raise ProjectError("Invalid generation snapshot in saved run.") from None
    raise ProjectError(f"No matching result for media {mid} in this run.")


def capture(run, index):
    """Build the public subset before committing a portable candidate, including on resume."""
    from .generation.providers import _prompt

    snap = run.get("prompt_snapshot", {})
    result = dict(
        source="recorded",
        run_id=run["id"],
        provider=run["adapter"],
        operation=run["operation"],
        result_index=index,
        inputs=[],
    )
    if snap:
        result.update(
            prompt=run.get("original_prompt", None if snap.get("subjects") else snap["text"]),
            prompt_id=snap.get("prompt_id"),
            negative_text=snap.get("negative_text"),
        )
        if run["adapter"] in ("kling", "elevenlabs"):
            result["effective_text"] = run.get("spoken_text") or _prompt(run)
    result["model"] = run.get("model")
    settings = {
        k: run[k]
        for k in (
            "parameters",
            "provider_parameters",
            "output_format",
            "control_fps",
            "synthesis_parameters",
            "render_parameters",
            "picture",
        )
        if run.get(k)
    }
    if settings:
        result["settings"] = settings
    if "resolved_inputs" not in run:
        result["incomplete"] = True
    for ref in run.get("resolved_inputs", []):
        mid = ref.get("subject_media") or ref.get("media") or ref.get("path")
        if not mid:
            result["incomplete"] = True
            continue
        result["inputs"].append(
            dict(media=mid, sha256=ref["sha256"], **{k: ref[k] for k in INPUT_FIELDS if k in ref})
        )
    for element in run.get("elements", []):
        name = element.get("entry") or element.get("alias")
        if name:
            result.setdefault("elements", []).append(name)
        else:
            result["incomplete"] = True
    for key, value in list(result.items()):
        if value is None or value == "":
            del result[key]
        elif not clean(value):
            del result[key]
            result["incomplete"] = True
    return result


def describe(row, dictionary):
    missing = [key for key in ("provider", "model", "prompt", "inputs") if key not in row]
    unavailable = [r["media"] for r in row.get("inputs", []) if r["media"] not in dictionary]
    unverified = [r["media"] for r in row.get("inputs", []) if not r.get("sha256")]
    return dict(
        record=row,
        partial=bool(missing or unavailable or unverified or row.get("incomplete")),
        unknown=missing,
        missing_media=unavailable,
        unverified_inputs=unverified,
    )


def draft(row):
    """An editable, detached fragment. No ledger, adapter or live prompt lookup."""
    return {
        k: v
        for k, v in row.items()
        if k not in ("source", "result_index", "run_id", "incomplete", "prompt_id")
    }
