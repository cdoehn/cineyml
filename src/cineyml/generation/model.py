"""Anbieterneutrale Produktionsdaten lesen und einen prüfbaren Auftrag auflösen."""

import json
import re
from collections import Counter

from ..assets import Catalog
from ..project.data import ProjectError
from ..screenplay import read_screenplay
from .adapters import adapters, protected
from .budget import limits, quote
from .templates import RENDER

TYPES = {"image", "video", "speech", "sound", "music"}
ROLES = {
    "reference_image": "image",
    "start_image": "image",
    "end_image": "image",
    "reference_video": "video",
    "source_audio": "audio",
}
OPERATIONS = {f"{kind}.generate": {kind} for kind in TYPES} | {
    **RENDER,
    "sound.synthesize": {"music", "sound"},
}


def index(doc, name, required, optional):
    entries = {}
    for item in doc[name].items() if name in doc.value else []:
        item.fields(("id", *required), optional)
        key = item["id"].text()
        if key in entries:
            item["id"].fail("Duplicate ID.")
        entries[key] = item
    return entries


def mapping(field):
    if not isinstance(field.value, dict):
        field.fail("Expected a mapping.")
    return field.value


def bind_inputs(catalog, job):
    result = []
    for ref in job["inputs"].items() if "inputs" in job.value else []:
        ref.fields(("role", "asset"))
        role = ref["role"].text()
        asset = catalog.get_asset(ref["asset"].text())
        kind = asset.value["kind"]
        if ROLES.get(role) != ("audio" if kind in ("music", "sound", "speech") else kind):
            ref.fail("Input role and media type do not match.")
        if "approval" not in asset.value:
            ref.fail(f"Asset {asset.value['id']} requires approval.")
        candidate = catalog.get_candidate(asset.value["id"], asset["approval"]["candidate"])
        media = candidate.verify()
        row = candidate.record.value
        result.append(
            dict(
                asset=candidate.asset,
                role=role,
                candidate=candidate.id,
                sha256=row["sha256"],
                path=row.get("media", row.get("path")),
                size_bytes=row["size_bytes"],
                mime_type=media.mime,
                **media.properties,
            )
        )
    counts = Counter(r["role"] for r in result)
    if any(n > 1 and role not in ("reference_image", "source_audio") for role, n in counts.items()):
        job.fail("This input role may occur only once.")
    return result


class Production:
    def __init__(self, project, registry=None):
        self.project = project
        self.registry = adapters() if registry is None else registry
        self.prompts = {}
        self.jobs = {}
        self.elements = {}
        self.profile = None
        self.budget = {}
        self.profile_id = project.manifest.value.get("generation_profile", "default")
        if "generation" not in project.manifest.value["files"]:
            return
        doc = project.document(project.file("generation"))
        doc.fields(optional=("prompts", "jobs", "profiles", "budget", "elements"))
        self.elements = index(
            doc, "elements", ("kind", "local_id", "name", "description", "references"), ("budget",)
        )
        if "budget" in doc.value:
            self.budget = limits(doc["budget"])
        self.prompts = index(
            doc, "prompts", ("type", "text"), ("negative_text", "tags", "references", "subjects")
        )
        self.jobs = index(
            doc,
            "jobs",
            ("operation", "target_asset", "candidate_count"),
            (
                "prompt",
                "inputs",
                "requirements",
                "content",
                "parameters",
                "voice",
                "budget",
                "elements",
                "subject_mode",
            ),
        )
        from .references import validate_references

        validate_references(project, self.prompts)
        subjects = None
        for item in self.prompts.values():
            if "subjects" in item.value:
                from ..subjects import Library

                subjects = subjects or Library(project)
                subjects.select(item)
            if item["type"].text() not in TYPES:
                item["type"].fail("Unknown prompt type.")
            item["text"].text()
            if "negative_text" in item.value:
                item["negative_text"].text()
            if "tags" in item.value:
                for tag in item["tags"].items():
                    tag.text()
        for job in self.jobs.values():
            operation = job["operation"].text()
            if operation not in OPERATIONS:
                job["operation"].fail("Unknown operation.")
            job["candidate_count"].positive(integer=True)
            job["target_asset"].text()
            synth = operation == "sound.synthesize" or operation in RENDER
            if synth and "prompt" in job.value:
                job.fail(f"{operation} expects a program without a prompt.")
            if not synth:
                if "prompt" not in job.value or job["prompt"].text() not in self.prompts:
                    job.fail("Missing or unknown prompt.")
                if self.prompts[job.value["prompt"]].value["type"] != operation.split(".")[0]:
                    job["prompt"].fail("Prompt type does not match operation.")
            if "subject_mode" in job.value:
                if (
                    synth
                    or not self.prompts[job.value["prompt"]].value.get("subjects")
                    or job["subject_mode"].text() not in ("auto", "elements", "images", "text")
                ):
                    job.fail(
                        "Use subject_mode auto, elements, images or text with a subject prompt."
                    )
            if "budget" in job.value:
                limits(job["budget"])
            if "parameters" in job.value and not synth:
                job.fail("Provider parameters belong in the route.")
            if operation != "speech.generate" and "voice" in job.value:
                job.fail("Use voice in a speech job.")
            if "content" in job.value:
                if operation == "speech.generate":
                    job["content"].fields(optional=("dialogue", "text"))
                    if len(job.value["content"]) != 1:
                        job["content"].fail("Specify either dialogue or text.")
                elif synth:
                    job["content"].fields(
                        ("program",), ("frame",) if operation == "image.render" else ()
                    )
                else:
                    job.fail("This job does not support content.")
            if "requirements" in job.value:
                fields = job["requirements"]
                fields.fields(
                    optional=("aspect_ratio", "width", "height", "duration_seconds", "loop")
                )
                for key in fields.value:
                    if key == "loop":
                        fields[key].boolean()
                    elif key == "aspect_ratio":
                        if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", fields[key].text()):
                            fields[key].fail("Expected an aspect ratio such as 16:9.")
                    else:
                        fields[key].positive(integer=key != "duration_seconds")
        if "profiles" not in doc.value:
            if self.jobs or self.elements or "generation_profile" in project.manifest.value:
                doc.fail("Missing active production profile.")
            return
        profiles = doc["profiles"]
        if self.profile_id not in mapping(profiles):
            profiles.fail("Missing active production profile.")
        for key in profiles.value:
            profile = profiles[key]
            profile.fields(("routes",), ("voices",))
            for op in mapping(profile["routes"]):
                if op not in OPERATIONS:
                    profile["routes"].fail("Unknown operation.")
                route = profile["routes"][op]
                if op in RENDER:
                    from .templates import template

                    route.fields(("adapter", "programs"), ("output_format",))
                    if route["adapter"].text() != "local":
                        route.fail("Local picture programs require adapter local.")
                    for alias in mapping(route["programs"]):
                        template(project, route["programs"][alias])
                elif op == "sound.synthesize":
                    route.fields(("adapter", "programs"), ("output_format",))
                    from .csound import program_file

                    for alias in mapping(route["programs"]):
                        program_file(project, route["programs"][alias])
                else:
                    route.fields(
                        ("adapter", "account", "model"),
                        (
                            "output_format",
                            "pricing",
                            "parameters",
                            "keep_response",
                            "element_pricing",
                        ),
                    )
                    route["model"].text()
                    if not re.fullmatch("[a-z][a-z0-9-]{0,62}", route["account"].text()):
                        route["account"].fail(
                            "Use lowercase letters, digits and hyphens for the account ID."
                        )
                    if "keep_response" in route.value:
                        route["keep_response"].boolean()
                    if "parameters" in route.value:
                        mapping(route["parameters"])
                    quote(route)
                    if "element_pricing" in route.value:
                        quote(route, "element_pricing")
                route["adapter"].text()
                if "output_format" in route.value:
                    route["output_format"].text()
            if "voices" in profile.value:
                for alias in mapping(profile["voices"]):
                    voice = profile["voices"][alias]
                    voice.fields(("adapter", "account", "external_voice_id"))
                    for field in voice.value:
                        voice[field].text()
        self.profile = profiles[self.profile_id]

    def entry(self, kind, key):
        choices = self.prompts if kind == "prompt" else self.jobs
        if key not in choices:
            raise ProjectError("Unknown prompt." if kind == "prompt" else "Unknown job.")
        return choices[key]

    def route(self, op):
        if not self.profile or op not in self.profile.value["routes"]:
            raise ProjectError(f"The active profile lacks a route for {op}.")
        return self.profile["routes"][op]

    def request(self, key, *, ready=False, catalog=None):
        job = self.entry("job", key)
        data = job.value
        catalog = catalog or Catalog(self.project)
        op = data["operation"]
        route = self.route(op)
        config = route.value
        adapter = self.registry.get(config["adapter"])
        if not adapter or op not in adapter.operations:
            route.fail("Adapter or operation unavailable.")
        kind = catalog.get_asset(data["target_asset"]).value["kind"]
        if kind not in OPERATIONS[op]:
            job["target_asset"].fail("Target asset does not match operation.")
        request = dict(
            job=key,
            operation=op,
            target_asset=data["target_asset"],
            kind=kind,
            profile=self.profile_id,
            adapter=config["adapter"],
            account=config.get("account"),
            model=config.get("model"),
            output_format=config.get("output_format"),
            requested_candidate_count=data["candidate_count"],
            resolved_inputs=bind_inputs(catalog, job),
            parameters=data.get("requirements", {}),
            pricing=quote(route),
            limits={
                "project": self.budget,
                "job": limits(job["budget"]) if "budget" in data else {},
            },
            keep_response=config.get("keep_response", False),
        )
        if "prompt" in data:
            prompt = dict(self.prompts[data["prompt"]].value)
            prompt.pop("references", None)
            prompt["prompt_id"] = prompt.pop("id")
            request["prompt_snapshot"] = prompt
            if self.project.portable and prompt.get("subjects"):
                request["original_prompt"] = prompt["text"]
        if op == "speech.generate":
            content = data.get("content", {})
            alias = data.get("voice")
            text = content.get("text", request["prompt_snapshot"]["text"])
            if "dialogue" in content:
                script = read_screenplay(self.project)
                line = script.dialogues.get(job["content"]["dialogue"].text())
                if not line:
                    job.fail("Unknown dialogue.")
                text = line.value["text"]
                alias = alias or script.characters[line.value["character"]].value.get("voice")
                request["dialogue"] = line.value["id"]
            elif "text" in content:
                job["content"]["text"].text()
            if "voice" in data:
                job["voice"].text()
            voice = self.profile.value.get("voices", {}).get(alias)
            if not voice or any(voice[k] != config[k] for k in ("account", "adapter")):
                job.fail("Missing voice or wrong provider or account.")
            request.update(
                voice=alias, external_voice_id=voice["external_voice_id"], spoken_text=text
            )
        if op in RENDER:
            from .templates import picture_snapshot

            if "content" not in data:
                job.fail("Local rendering requires content.program.")
            request.update(picture_snapshot(self.project, route, job))
            for filename, resource in request["program"]["resources"].items():
                request["resolved_inputs"].append(
                    dict(role="program_resource", name=filename, **resource)
                )
        if op == "sound.synthesize":
            from .csound import program_snapshot

            request.update(program_snapshot(self.project, route, job))
            request["control_fps"] = str(self.project.fps)
        if "elements" in data:
            from .elements import resolve_elements

            request["elements"] = resolve_elements(self, job["elements"], request)
        request["provider_parameters"] = config.get("parameters", {})
        if request.get("prompt_snapshot", {}).get("subjects"):
            if request.get("elements"):
                job.fail("Choose subjects or legacy elements.")
            if ready:
                from ..subjects import provider

                provider(request["adapter"]).prepare_job(
                    self.project,
                    self.prompts[data["prompt"]],
                    request,
                    data.get("subject_mode", "auto"),
                )
        for ref in request["resolved_inputs"]:
            if ref["role"] != "reference_video":
                continue
            from .ledger import Ledger

            origin = catalog.candidates[ref["candidate"]].record.value.get("run")
            if origin:
                previous = Ledger(self.project).load(origin)
                if (
                    previous["adapter"] == request["adapter"]
                    and previous["account"] == request["account"]
                ):
                    for order in previous["orders"]:
                        if order.get("job_id") and ref["candidate"] in order["results"]:
                            ref["source_order"] = {
                                "job_id": order["job_id"],
                                "reference": order["reference"],
                            }
        request["provider_parameters"] = adapter.validate(request, ready=ready)
        encoded = json.dumps(request, ensure_ascii=False)
        if protected(encoded) != encoded:
            raise ProjectError("Credentials are not allowed in production data.")
        return request

    def validate(self):
        if self.elements:
            from .elements import definition

            for key in self.elements:
                definition(self, key)
        if self.jobs:
            catalog = Catalog(self.project)
            for key in self.jobs:
                self.request(key, catalog=catalog)
