"""Kling-Mehrbildelemente. Lokale IDs und externe Zuordnungen bleiben getrennt."""

from ..assets import Catalog
from ..project.data import Field, ProjectError
from ..screenplay import read_screenplay
from .adapters import credential, protected
from .budget import limits, quote
from .ledger import Ledger
from .model import bind_inputs

TAGS = {"scene": "o_106", "character": "o_102"}


def definition(model, key):
    if key not in model.elements:
        raise ProjectError("Unknown element.")
    item = model.elements[key]
    kind = item["kind"].text()
    script = read_screenplay(model.project)
    targets = {"scene": script.scenes, "character": script.characters}
    if kind not in targets or item["local_id"].text() not in targets[kind]:
        item.fail("Unknown screenplay character or scene.")
    if len(item["name"].text()) > 20 or len(item["description"].text()) > 100:
        item.fail("Kling allows up to 20 characters in a name and 100 in a description.")
    if "budget" in item.value:
        limits(item["budget"])
    ids = [ref.text() for ref in item["references"].items()]
    if not 2 <= len(ids) <= 4 or len(ids) != len(set(ids)):
        item.fail(
            "An element needs a front view and one to three distinct additional image assets."
        )
    route = model.route("image.generate")
    if route.value["adapter"] != "kling" or route.value["model"] != "kling-3.0-omni":
        route.fail("Elements require a Kling 3.0 Omni image route.")
    return item, route


def binding(model, key):
    item, route = definition(model, key)
    identity = {
        "adapter": "kling",
        "account": route.value["account"],
        "kind": item.value["kind"],
        "local_id": item.value["local_id"],
        "alias": key,
    }
    history = sorted(Ledger(model.project).all(), key=lambda run: run["created_at"])
    current = dict(identity)
    for run in history:
        if not run.get("element") or any(run.get(k) != v for k, v in identity.items()):
            continue
        if run["status"] == "completed":
            if run["operation"] == "element.create":
                current = {**identity, "element_id": run["element_id"], "run": run["id"]}
            elif current.get("element_id") == run["element_id"]:
                current = dict(identity)
        elif run["status"] != "failed":
            current["pending"] = run["id"]
    return current


def resolve_elements(model, field, request):
    if request["adapter"] != "kling":
        field.fail("This adapter does not support Kling elements.")
    result = []
    for alias in field.items():
        value = binding(model, alias.text())
        if (
            value["account"] != request["account"]
            or "element_id" not in value
            or "pending" in value
            or value in result
        ):
            alias.fail("No unique active binding for the Kling account.")
        result.append(value)
    return result


def element_request(model, key, action, confirm=None, *, ready):
    current = binding(model, key)
    if "pending" in current:
        raise ProjectError(f"Element has a pending run. Check {current['pending']}.")
    item, route = definition(model, key)
    deleting = action == "delete"
    if deleting != ("element_id" in current):
        raise ProjectError("Element already exists or has no binding to delete.")
    if deleting and confirm != f"{current['account']}:{current['element_id']}":
        raise ProjectError("Deletion requires --confirm with the exact ACCOUNT:ELEMENT-ID.")
    refs = []
    if not deleting:
        job = Field(
            {
                "inputs": [
                    {"role": "reference_image", "asset": ref} for ref in item.value["references"]
                ]
            },
            item.file,
            item.key,
        )
        refs = bind_inputs(Catalog(model.project), job)
        if len(set(r["sha256"] for r in refs)) != len(refs):
            item.fail("Use distinct views of the element.")
        if any(
            r["mime_type"] not in ("image/png", "image/jpeg")
            or r["size_bytes"] > 10485760
            or min(r["width"], r["height"]) < 300
            or not 0.4 <= r["width"] / r["height"] <= 2.5
            for r in refs
        ):
            item.fail("Kling references must be JPEG or PNG and meet the size requirements.")
    if ready:
        credential("kling", current["account"])
    data = dict(
        current,
        job=f"element.{action}.{key}",
        operation=f"element.{action}",
        element=True,
        profile=model.profile_id,
        name=item.value["name"],
        description=item.value["description"],
        model=route.value["model"],
        requested_candidate_count=1,
        resolved_inputs=refs,
        parameters={},
        provider_parameters={"tag": TAGS[current["kind"]]},
        keep_response=False,
        pricing=quote(route, "element_pricing"),
        limits={
            "project": model.budget,
            "job": limits(item["budget"]) if "budget" in item.value else {},
        },
    )
    if protected(str(data)) != str(data):
        item.fail("Credentials are not allowed in production data.")
    return data
