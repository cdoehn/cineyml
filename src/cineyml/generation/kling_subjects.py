"""Translate film subjects at the Kling boundary. App and API identities never mix."""

from base64 import b64encode
from uuid import uuid4

from ..project.data import ProjectError
from ..storage.objects import cached
from . import kling_cli, transport
from .adapters import identifier, protected

CATEGORIES = {
    "character": ("Characters", "o_102"),
    "creature": ("Animals", "o_103"),
    "prop": ("Items", "o_104"),
    "vehicle": ("Items", "o_104"),
    "costume": ("Costumes", "o_105"),
    "location": ("Scenes", "o_106"),
    "effect": ("Effects", "o_107"),
}
API = "/v1/general/advanced-custom-elements"


def identity(value):
    if type(value) is int:
        value = str(value)
    if not identifier(value) or value.startswith("-"):
        raise ProjectError("Expected a valid Kling element ID.")
    return value


def label(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value.startswith("-")
        or "\0" in value
        or protected(value) != value
    ):
        raise ProjectError("Expected a nonempty element field without credentials or flags.")
    return value


def _unwrap(reply):
    if not isinstance(reply, dict):
        raise ProjectError("Unrecognized Kling response.")
    if reply.get("success") is False or reply.get("code", 0) not in (0, "0", 200, "200"):
        raise ProjectError("Kling did not confirm the element request.")
    data = reply.get("body", reply.get("data", reply))
    if isinstance(data, dict):
        for key in ("element", "elementInfo", "data"):
            if isinstance(data.get(key), dict):
                return data[key]
        return data
    raise ProjectError("Kling returned no element data.")


def api_reply(raw):
    try:
        reply = kling_cli._read_json(raw)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ProjectError("Invalid response for the Kling element.") from exc
    if not isinstance(reply, dict) or reply.get("code", 0) not in (0, "0", 200, "200"):
        raise ProjectError("Kling did not confirm the element request.")
    return reply


def _element_id(data):
    return identity(data.get("elementId", data.get("element_id", data.get("id"))))


def get(scope, external_id, *, page=1):
    eid = identity(external_id)
    if scope.via == "app":
        data = _unwrap(kling_cli._app(["element_get", "--quiet", eid]))
    else:
        if page <= 0:
            raise ProjectError("Use a positive library page.")
        response = transport.api("kling", scope.account, API + f"?pageNum={page}&pageSize=30")[0]
        reply = api_reply(response)
        rows = reply.get("data")
        if not isinstance(rows, list):
            raise ProjectError("Kling did not return a custom element list.")
        found = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            result = row.get("task_result")
            values = result.get("elements", []) if isinstance(result, dict) else [row]
            if isinstance(values, list):
                found.extend(
                    item
                    for item in values
                    if isinstance(item, dict)
                    and str(item.get("element_id")) == eid
                    and item.get("status", "succeed") == "succeed"
                )
        if len(found) != 1:
            raise ProjectError("No matching element on this account page. Check --page.")
        data = found[0]
    if _element_id(data) != eid:
        raise ProjectError("Received a different Kling element.")
    name = data.get("elementName") or data.get("element_name") or data.get("name")
    kind = data.get("elementType") or data.get("reference_type") or data.get("type")
    if not isinstance(kind, str):
        if scope.via == "app":
            raise ProjectError("Missing or unsupported element type. Inspect element_get.")
        kind = "image"
    kind = {"image_refer": "image", "video_refer": "video"}.get(kind.lower(), kind.lower())
    if kind not in ("image", "video"):
        raise ProjectError("Missing or unsupported element type. Inspect the library.")
    return dict(
        external_id=eid,
        external_name=label(name or eid),
        external_type=kind or "image",
        status="bound",
    )


def proposed(sub, scope, args):
    images = sub.sources("image")
    if args.image:
        choices = {r["media"]: r["sha256"] for r in sub.references if r["kind"] == "image"}
        if (
            args.video
            or not 2 <= len(args.image) <= 4
            or any(mid not in choices for mid in args.image)
            or len({choices[mid] for mid in args.image}) != len(args.image)
        ):
            raise ProjectError(
                "Choose two to four distinct image references with --image, or one --video."
            )
        images = args.image
    if args.video:
        if not any(r["kind"] == "video" and r["media"] == args.video for r in sub.references):
            raise ProjectError("Choose a video reference of this subject with --video MEDIA.")
        sources = [args.video]
    else:
        sources = images
    tag = 0 if scope.via == "app" else 1
    category = label(args.tag or CATEGORIES[sub.kind][tag])
    if scope.via == "api" and category not in {v[1] for v in CATEGORIES.values()}:
        raise ProjectError("Choose a documented Kling category ID.")
    name = label(args.name or (sub.entry + ("-" + sub.state if sub.state else "")))
    description = label(args.description or sub.description)
    reason = None
    if not args.video and not 2 <= len(images) <= 4:
        reason = "Provide 2 to 4 distinct images or explicitly select one video."
    if scope.via == "api" and (len(name) > 20 or len(description) > 100):
        reason = "Use --name up to 20 and --description up to 100 characters for Kling."
    if scope.via == "api" and args.video and sub.kind != "character":
        reason = "The developer video reference route is for characters only."
    return dict(
        external_name=name,
        external_type="video" if args.video else "image",
        tag=category,
        description=description,
        sources=sources,
        reason=reason,
    )


def _api_result(data):
    task = identity(data.get("task_id"))
    if data.get("task_status") == "failed":
        return dict(status="failed", task=task)
    if data.get("task_status") != "succeed":
        return dict(status="pending", task=task)
    task_result = data.get("task_result")
    result = task_result.get("elements") if isinstance(task_result, dict) else None
    if (
        not isinstance(result, list)
        or len(result) != 1
        or not isinstance(result[0], dict)
        or result[0].get("status", "succeed") != "succeed"
    ):
        raise ProjectError("No unique successful element result.")
    return dict(status="bound", task=task, external_id=_element_id(result[0]))


def refresh(scope, row):
    task = identity(row["task"])
    data = _unwrap(api_reply(transport.api("kling", scope.account, API + "/" + task)[0]))
    result = _api_result(data)
    if result["task"] != task:
        raise ProjectError("Mismatched element task.")
    return result


def create(project, bindings, sub, plan):
    scope = bindings.scope
    video = plan["external_type"] == "video"
    name, description, tag = plan["external_name"], plan["description"], plan["tag"]
    files = [cached(project, mid) for mid in plan["sources"]]
    if scope.via == "app":
        cmd = [
            "element_create",
            "--quiet",
            "--name",
            name,
            "--description",
            description,
            "--tag",
            tag,
        ]
        for n, path in enumerate(files):
            cmd.extend(["--video" if video else "--secondary" if n else "--cover", str(path)])
    else:
        payload = dict(
            element_name=name,
            element_description=description,
            external_task_id=uuid4().hex,
            tag_list=[{"tag_id": tag}],
        )
        if video:
            payload.update(
                reference_type="video_refer",
                element_video_list={
                    "refer_videos": [{"video_url": b64encode(files[0].read_bytes()).decode()}]
                },
            )
        else:
            if any(
                path.stat().st_size > 10485760 or path.suffix not in (".png", ".jpg", ".jpeg")
                for path in files
            ):
                raise ProjectError("Use JPEG or PNG views of at most 10 MiB each.")
            images = [b64encode(p.read_bytes()).decode() for p in files]
            payload.update(
                reference_type="image_refer",
                element_image_list=dict(
                    frontal_image=images[0], refer_images=[dict(image_url=v) for v in images[1:]]
                ),
            )
        from .adapters import credential

        credential("kling", scope.account)
    row = bindings.record(
        sub,
        status="uncertain",
        external_name=name,
        external_type=plan["external_type"],
        tag=tag,
        sources=plan["sources"],
    )
    if scope.via == "app":
        try:
            answer = _unwrap(kling_cli._app(cmd))
        except kling_cli.AppUnavailable:
            row.update(status="failed")
            bindings.save()
            raise
        row.update(status="bound", external_id=_element_id(answer))
    else:
        try:
            data = transport.api("kling", scope.account, API, payload)[0]
        except transport.TransportError as exc:
            if exc.code in ("denied", "rate_limit"):
                row.update(status="failed")
                bindings.save()
            raise
        row.update(_api_result(_unwrap(api_reply(data))))
    bindings.save()
    return row


def verify(scope, row):
    remote = get(scope, row["external_id"])
    if (
        remote["external_type"] != row["external_type"]
        or remote["external_name"] != row["external_name"]
    ):
        raise ProjectError("Element changed or wrong app login. Inspect the library before use.")


def resolve(project, prompt, scope, mode, *, allow_elements, allow_images):
    """Project choices stay portable. Return private provider data separately."""
    from ..subjects import Bindings, Library, digest

    library = Library(project)
    bindings = Bindings(project, scope) if allow_elements and mode in ("elements", "auto") else None
    rows = []
    images = {}
    elements = {}
    replaced = set()
    for sub in library.select(prompt):
        remote = bindings.current(sub) if bindings else None
        row = dict(entry=sub.entry, state=sub.state, fingerprint=sub.fingerprint)
        views = sub.sources("image")
        suffix = sub.entry + (" (" + sub.state + ")" if sub.state else "")
        if remote and remote["status"] == "bound":
            eid = identity(remote["external_id"])
            if eid in elements:
                raise ProjectError("Different subjects point to the same external element.")
            elements[eid] = remote
            replaced.update(project.dictionary[mid]["sha256"] for mid in views)
            row.update(method="element", binding_digest=digest(remote), replaced_images=len(views))
        elif mode == "elements":
            raise ProjectError(
                f"No usable element for {suffix}. Check the model, account and subject status."
            )
        elif allow_images and views and mode in ("images", "auto"):
            for mid in views:
                images.setdefault(project.dictionary[mid]["sha256"], mid)
            row.update(method="images", media=views)
        elif mode == "images":
            raise ProjectError(f"No usable reference images for {suffix} on this route.")
        else:
            row.update(method="text")
        if row["method"] != "element":
            row["description"] = sub.description
        rows.append(row)
    return rows, list(images.values()), list(elements.values()), len(replaced.difference(images))


def instructions(rows, labels):
    lines = []
    iterator = iter(labels)
    for row in rows:
        key = row["entry"] + (" (" + row["state"] + ")" if row["state"] else "")
        detail = next(iterator) if row["method"] == "element" else row["description"]
        lines.append(key + " — " + detail)
    return "\n" + "\n".join(lines) if lines else ""


def capacity(data, tool, args, rows, images, elements, saved):
    omni = tool == "omni_ref_video"
    v4 = data.get("model") in ("kling-video-v4_0", "kling-video-v4_0_flash")
    other = data.get("inputs", [])
    if not isinstance(other, list) or not all(isinstance(r, dict) for r in other):
        raise ProjectError("Expected app input slots.")
    slots = [str(r.get("slot", "")).lower() for r in other]
    distinct = len(set(slots)) == len(slots)
    if not distinct or (images and any("image" in k for k in slots)):
        raise ProjectError(
            "Avoid conflicting app image slots. Use elements or remove the extra input."
        )
    report = dict(
        subjects=rows,
        images=len(images),
        elements=len(elements),
        other_inputs=len(slots),
        total=len(images) + len(elements) + len(slots),
        saved_image_slots=saved,
    )
    cap = 15 if omni and v4 else 10 if tool == "image_to_image" else 7
    maximum = (7 if v4 else cap) if omni and (v4 or args.max_elements) else 0
    if args.max_references is not None:
        cap = min(cap, args.max_references)
    if args.max_elements is not None:
        maximum = min(maximum, args.max_elements)
    report.update(reference_limit=cap, element_limit=maximum)
    if (
        report["total"] > cap
        or len(elements) > maximum
        or len(images) + sum("image" in k for k in slots) > 10
        or v4
        and elements.count("video") > 3
    ):
        raise ProjectError(
            f"Reference capacity exceeded ({report['total']} total, {len(elements)} elements, limits {cap}/{maximum}). Bind more subjects or change the request."
        )
    return report


def app_subjects(project, tool, data, args):
    from ..subjects import scope_for
    from .model import Production

    pointer = data.get("prompt")
    prompt = None
    if isinstance(pointer, dict) and set(pointer) == {"$prompt"}:
        prompt = Production(project).entry("prompt", label(pointer["$prompt"]))
    if not prompt or not prompt.value.get("subjects"):
        if args.subject_mode != "auto":
            raise ProjectError("Select a local prompt with subjects for --subject-mode.")
        if "elements" not in data and args.max_references is None and args.max_elements is None:
            return data, [], None
        if tool != "omni_ref_video" or not data.get("model"):
            raise ProjectError("App element bindings require an Omni reference model.")
        elements = data.get("elements", [])
        if "elements" in data:
            app_bindings(elements, pointer)
        report = capacity(data, tool, args, [], [], [e["type"] for e in elements], 0)
        return data, [], report
    if "elements" in data:
        raise ProjectError("Use portable subjects or explicit element IDs, not both.")
    if tool not in (
        "omni_ref_video",
        "image_to_image",
        "image_to_video",
        "text_to_image",
        "text_to_video",
    ):
        raise ProjectError("This tool cannot resolve image or video subjects.")
    if prompt.value["type"] != ("image" if tool.endswith("_image") else "video"):
        raise ProjectError("Prompt type does not match the Kling app operation.")
    scope = scope_for("kling", "app", args.account)
    omni = tool == "omni_ref_video"
    model = data.get("model")
    if not isinstance(model, str) or not model:
        raise ProjectError("Select an app model for subject planning.")
    v4 = model in ("kling-video-v4_0", "kling-video-v4_0_flash")
    rows, images, elements, saved = resolve(
        project,
        prompt,
        scope,
        args.subject_mode,
        allow_elements=omni and args.max_elements != 0 and (v4 or args.max_elements is not None),
        allow_images=omni or tool == "image_to_image",
    )
    report = capacity(data, tool, args, rows, images, [e["external_type"] for e in elements], saved)
    options = []
    if args.submit:
        for record in elements:
            verify(scope, record)
        for mid in images:
            options.extend(["--image", str(cached(project, mid))])
    data = dict(data)
    if elements:
        data["elements"] = [
            dict(id=e["external_id"], bindName=e["external_name"], type=e["external_type"])
            for e in elements
        ]
    if elements and not images and not report["other_inputs"]:
        data.setdefault("aspect_ratio", "16:9")
    snapshot = dict(prompt.value)
    snapshot["text"] += instructions(rows, ["<<<" + e["external_id"] + ">>>" for e in elements])
    data["prompt"] = kling_cli._prompt(dict(prompt_snapshot=snapshot))
    if protected(data["prompt"]) != data["prompt"]:
        raise ProjectError("Invalid subject prompt.")
    return data, options, report


def prepare_job(project, prompt, request, mode):
    from ..subjects import Scope

    scope = Scope("kling", "api", request["account"])
    omni = request["model"] == "kling-3.0-omni"
    rows, images, elements, saved = resolve(
        project, prompt, scope, mode, allow_elements=omni, allow_images=omni
    )
    if elements:
        if request.get("elements"):
            raise ProjectError("Choose local subjects or legacy element aliases for this order.")
        request["elements"] = [
            {k: row[k] for k in ("entry", "state", "fingerprint", "binding_digest")}
            for row in rows
            if row["method"] == "element"
        ]
    for mid in images:
        rec = project.dictionary[mid]
        request["resolved_inputs"].append(
            dict(
                subject_media=mid,
                role="reference_image",
                sha256=rec["sha256"],
                size_bytes=rec["size_bytes"],
                mime_type=rec["mime_type"],
                **rec["properties"],
            )
        )
    roles = [ref["role"] for ref in request["resolved_inputs"]]
    total_limit = (
        10 if request["operation"] == "image.generate" else 5 if "reference_video" in roles else 7
    )
    request["subject_plan"] = dict(
        subjects=rows,
        other_inputs=len(roles) - len(images),
        reference_limit=total_limit if omni else 2,
        element_limit=total_limit if omni else 0,
        images=len(images),
        elements=len(elements),
        total=len(request["resolved_inputs"]) + len(request.get("elements", [])),
        saved_image_slots=saved,
    )
    request["prompt_snapshot"]["text"] += instructions(
        rows, [f"<<<element_{i + 1}>>>" for i in range(len(elements))]
    )


def for_submission(project, request):
    """Inject bound IDs only in the transient provider request, never in the ledger."""
    from ..subjects import Bindings, Library, Scope, digest

    if not request.get("subject_plan") or not request["subject_plan"]["elements"]:
        return request
    library = Library(project)
    bindings = Bindings(project, Scope("kling", "api", request["account"]))
    elements = []
    for row in request["elements"]:
        sub = library.get(row["entry"], row["state"])
        current = bindings.current(sub)
        if not current or digest(current) != row["binding_digest"] or current["status"] != "bound":
            raise ProjectError("Subject binding changed.")
        elements.append({"element_id": identity(current["external_id"])})
    return dict(request, elements=elements)


def app_edit(project, tool, data):
    fields = {"name", "description", "tag", "secondary", "video", "voice"}
    if tool == "element_create":
        fields.add("cover")
    else:
        fields.add("id")
    if set(data) - fields or not data:
        raise ProjectError("Use element name, description, tag, cover, secondary, video or voice.")
    cmd = [tool, "--quiet"]
    create = tool == "element_create"
    if not create:
        cmd.append(identity(data.get("id")))
        if tool == "element_delete":
            if set(data) != {"id"}:
                raise ProjectError("Delete only accepts an element id.")
            return cmd
        if set(data) == {"id"}:
            raise ProjectError("Specify a change to the element.")
    for key in ("name", "description"):
        if key in data or create:
            cmd.extend(["--" + key, label(data.get(key))])
    if create or "tag" in data:
        tags = data.get("tag")
        if not isinstance(tags, list):
            tags = [tags]
        if not tags:
            raise ProjectError("Provide at least one tag.")
        for tag in tags:
            cmd.extend(["--tag", label(tag)])
    if "video" in data and ("cover" in data or "secondary" in data):
        raise ProjectError("Choose video or image views.")
    if create and "video" not in data and not ("cover" in data and "secondary" in data):
        raise ProjectError("Provide a video or cover plus secondary views.")
    seen = set()
    for key, kind in [
        ("cover", "image"),
        ("secondary", "image"),
        ("video", "video"),
        ("voice", "audio"),
    ]:
        if key not in data:
            continue
        ids = data[key] if key == "secondary" else [data[key]]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 3:
            raise ProjectError("Use 1 to 3 secondary image assets.")
        for asset in ids:
            if key == "voice" and asset == "" and not create:
                cmd.extend(["--voice", ""])
                continue
            candidate = kling_cli._asset(project, asset)
            record = candidate.record.value
            if (
                not record["mime_type"].startswith(kind + "/")
                or key == "voice"
                and record["mime_type"] != "audio/mpeg"
                or record["sha256"] in seen
            ):
                raise ProjectError("Use distinct approved assets matching each element slot.")
            seen.add(record["sha256"])
            cmd.extend(["--" + key, str(candidate.path)])
    return cmd


def app_bindings(values, prompt):
    import json

    ids = set()
    if not isinstance(values, list) or not values:
        raise ProjectError("Provide a nonempty elements array.")
    for val in values:
        if (
            not isinstance(val, dict)
            or set(val) != {"id", "bindName", "type"}
            or val["type"] not in ("image", "video")
        ):
            raise ProjectError("Each binding needs id, bindName and type (image or video).")
        eid = identity(val["id"])
        label(val["bindName"])
        if eid in ids or not isinstance(prompt, str) or "<<<" + eid + ">>>" not in prompt:
            raise ProjectError("Use unique elements and reference each as <<<ID>>> in the prompt.")
        ids.add(eid)
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def register(actions):
    from ..commands import group, leaf

    root = group(
        actions, "element", "Read the element library of the separately signed-in Kling app."
    )
    options = [
        ("--dry-run", "Preview the request offline. Default."),
        ("--submit", "Read from the current app login."),
    ]
    leaf(root, "list", "List remote Kling app elements and IDs.", "--dry-run", library, [], options)
    leaf(
        root,
        "show",
        "Read a Kling app element by its external ID.",
        "42 --dry-run",
        library,
        [("id", "ID", "Kling element ID.")],
        options,
    )


def library(args):
    from ..commands import emit

    if args.submit and args.dry_run:
        raise ProjectError("Choose --submit or --dry-run.")
    command = (
        ["element_get", "--quiet", identity(args.id)]
        if hasattr(args, "id")
        else ["element_list", "--quiet"]
    )
    if not args.submit:
        return emit(args, dict(dry_run=True, tool=command[0]))
    return emit(args, kling_cli._clean(kling_cli._app(command)))
