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
        raise ProjectError("Unbekanntes Element.")
    item = model.elements[key]
    kind = item["kind"].text()
    script = read_screenplay(model.project)
    targets = {"scene": script.scenes, "character": script.characters}
    if kind not in targets or item["local_id"].text() not in targets[kind]:
        item.fail("Unbekannte Figur oder Szene im Drehbuch.")
    if len(item["name"].text()) > 20 or len(item["description"].text()) > 100:
        item.fail("Kling erlaubt höchstens 20 Zeichen im Namen und 100 in der Beschreibung.")
    if "budget" in item.value:
        limits(item["budget"])
    ids = [ref.text() for ref in item["references"].items()]
    if not 2 <= len(ids) <= 4 or len(ids) != len(set(ids)):
        item.fail(
            "Element benötigt ein Frontbild und ein bis drei weitere verschiedene Bild-Assets."
        )
    route = model.route("image.generate")
    if route.value["adapter"] != "kling" or route.value["model"] != "kling-3.0-omni":
        route.fail("Elemente benötigen eine Kling-3.0-Omni-Bildroute.")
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
        field.fail("Diese Anbindung unterstützt keine Kling-Elemente.")
    result = []
    for alias in field.items():
        value = binding(model, alias.text())
        if (
            value["account"] != request["account"]
            or "element_id" not in value
            or "pending" in value
            or value in result
        ):
            alias.fail("Keine eindeutige aktive Zuordnung zum Kling-Konto.")
        result.append(value)
    return result


def element_request(model, key, action, confirm=None, *, ready):
    current = binding(model, key)
    if "pending" in current:
        raise ProjectError(f"Element hat einen offenen Lauf. Prüfe {current['pending']}.")
    item, route = definition(model, key)
    deleting = action == "delete"
    if deleting != ("element_id" in current):
        raise ProjectError("Element ist bereits vorhanden oder zum Löschen nicht zugeordnet.")
    if deleting and confirm != f"{current['account']}:{current['element_id']}":
        raise ProjectError("Löschen erfordert --confirm mit der exakten Angabe KONTO:ELEMENT-ID.")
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
            item.fail("Verwende verschiedene Ansichten des Elements.")
        if any(
            r["mime_type"] not in ("image/png", "image/jpeg")
            or r["size_bytes"] > 10485760
            or min(r["width"], r["height"]) < 300
            or not 0.4 <= r["width"] / r["height"] <= 2.5
            for r in refs
        ):
            item.fail(
                "Kling-Referenzbilder müssen JPEG oder PNG sein und den Bildmaßen entsprechen."
            )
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
        item.fail("Zugangsdaten sind in Produktionsdaten unzulässig.")
    return data
