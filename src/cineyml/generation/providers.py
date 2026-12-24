"""Managed Kling and ElevenLabs orders. Do not retain raw provider responses."""

import base64
import hashlib
import json
from urllib.parse import urlencode

from ..project.data import ProjectError
from . import transport
from .adapters import Reply, Result, credential, identifier
from .budget import amount, currency


def _send(request, path, body):
    try:
        return transport.api(request["adapter"], request["account"], path, body)
    except transport.TransportError as error:
        if error.code in ("rate_limit", "denied"):
            return Reply("rejected", error=str(error))
        raise


def _subset(actual, allowed):
    if set(actual) - set(allowed):
        raise ProjectError("This mode does not support the requested option or media requirement.")


def _prompt(request):
    prompt = request["prompt_snapshot"]
    text = prompt["text"]
    if "negative_text" in prompt:
        text += "\nAvoid: " + prompt["negative_text"]
    return text


def _encoded(binary):
    return base64.b64encode(binary).decode("ascii")


def _json(content):
    try:
        doc = json.loads(content)
        if isinstance(doc, dict) and doc.get("code") == 0:
            return doc["data"]
    except ValueError, KeyError, RecursionError:
        pass
    raise transport.TransportError("transfer")


def _usage(item):
    usage = {}
    for entry in [item, item.get("usage"), item.get("billing"), item.get("consumption")]:
        if not isinstance(entry, dict):
            continue
        if entry.get("currency") and entry.get("cost") is not None:
            usage.update(currency=entry["currency"], cost=entry["cost"])
        for name in ("units", "credits", "list_price"):
            if name in entry:
                usage[name] = entry[name]
        if entry.get("charge_type") == "unit":
            usage["units"] = entry.get("amount", entry.get("unit"))
    # Kling kann eine Bestellung auf mehrere Pakete und Guthaben aufteilen.
    billing = item.get("billing")
    if isinstance(billing, list):
        charges = {}
        try:
            for entry in billing:
                if not isinstance(entry, dict):
                    continue
                if entry.get("charge_type") == "unit":
                    usage["units"] = str(
                        amount(usage.get("units", 0)) + amount(entry.get("amount"))
                    )
                if entry.get("charge_type") == "cash":
                    code = currency(entry.get("currency"))
                    charges[code] = charges.get(code, 0) + amount(entry.get("amount"))
        except ProjectError:
            return {}
        if len(charges) == 1:
            unit, value = next(iter(charges.items()))
            usage.update(currency=unit, cost=str(value))
    return usage


def _reply(item):
    status = item.get("status")
    key = item.get("id")
    if not identifier(key):
        raise transport.TransportError("transfer")
    mapped = {
        "submitted": "submitted",
        "processing": "running",
        "succeeded": "completed",
        "failed": "failed",
    }
    if not isinstance(status, str) or status not in mapped:
        raise transport.TransportError("transfer")
    reply = Reply(mapped[status], key, usage=_usage(item))
    if status == "succeeded":
        rows = item.get("outputs", [])
        if not isinstance(rows, list):
            raise transport.TransportError("transfer")
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                row = {}
            identity = str(row.get("id") or index)
            # Weder signierte URLs noch unkontrollierte Metadaten verlassen den Adapter.
            reply.outputs.append(
                Result(hashlib.sha256(identity.encode()).hexdigest(), row.get("url", ""))
            )
    return reply


def _preview45(request, ready):
    params = request["parameters"]
    opts = request["provider_parameters"]
    _subset(params, ("duration_seconds", "aspect_ratio"))
    _subset(opts, ("resolution", "prompt_mode"))
    if (
        request["operation"] != "video.generate"
        or request.get("elements")
        or request["output_format"] is not None
    ):
        raise ProjectError(
            "Kling 4.5 Preview requires a video job without elements or an output format."
        )
    settings = dict(
        resolution=opts.get("resolution", "1080p"), duration=params.get("duration_seconds", 5)
    )
    if settings["resolution"] not in ("480p", "1080p"):
        raise ProjectError("Choose 480p draft or 1080p for Kling 4.5 Preview.")
    duration = settings["duration"]
    if not 3 <= duration <= 45 or int(duration) != duration:
        raise ProjectError("Kling 4.5 Preview requires 3 to 45 whole seconds.")
    settings["duration"] = int(duration)
    if "prompt_mode" in opts:
        if opts["prompt_mode"] not in ("director", "precision"):
            raise ProjectError("Choose director or precision for prompt_mode.")
        settings["prompt_mode"] = opts["prompt_mode"]
    text = _prompt(request)
    ascii_count = sum(ch.isascii() for ch in text)
    if ascii_count * 22 + (len(text) - ascii_count) * 52 > 52000 * 22:
        raise ProjectError("Kling 4.5 Preview prompt exceeds the combined character limit.")
    refs = request["resolved_inputs"]
    ratio = params.get("aspect_ratio")
    if refs:
        if sorted(r["role"] for r in refs) not in (["start_image"], ["end_image", "start_image"]):
            raise ProjectError("Provide a start image and optionally one end image.")
        for ref in refs:
            w, h = ref["width"], ref["height"]
            if (
                ref["mime_type"] not in ("image/png", "image/jpeg")
                or ref["size_bytes"] > 30 * 1024**2
                or min(w, h) < 300
                or not 0.4 <= w / h <= 2.5
            ):
                raise ProjectError(
                    "Kling 4.5 Preview needs JPEG or PNG up to 30 MB, at least 300 px per side and a ratio between 2:5 and 5:2."
                )
            if ratio:
                a, b = map(int, ratio.split(":"))
                if w * b != h * a:
                    raise ProjectError("Keyframe and requested aspect ratio do not match.")
    else:
        if ratio and ratio not in ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16"):
            raise ProjectError("Unsupported Kling 4.5 Preview aspect ratio.")
        settings["aspect_ratio"] = ratio or "16:9"
    if ready:
        credential("kling", request["account"])
    return settings


class Kling:
    operations = frozenset({"image.generate", "video.generate"})
    poll_after_submit = True

    def validate(self, request, *, ready):
        image = request["operation"] == "image.generate"
        params = request["parameters"]
        opts = request["provider_parameters"]
        if request["model"] == "kling-4.5-preview":
            return _preview45(request, ready)
        if request["model"] != "kling-3.0-omni":
            raise ProjectError(
                "Unsupported Kling model. Choose kling-3.0-omni or kling-4.5-preview for managed jobs."
            )
        _subset(params, ("aspect_ratio",) if image else ("aspect_ratio", "duration_seconds"))
        _subset(opts, ("resolution",) if image else ("resolution", "audio"))
        if request["output_format"] is not None:
            raise ProjectError("Kling chooses the output format.")
        refs = request["resolved_inputs"]
        roles = [r["role"] for r in refs]
        elements = request.get("elements", [])
        if image and (set(roles) - {"reference_image"} or len(refs) + len(elements) > 10):
            raise ProjectError("Kling images support at most ten references and elements combined.")
        if not image:
            if "end_image" in roles and "start_image" not in roles:
                raise ProjectError("An end frame requires a start frame.")
            if "source_audio" in roles:
                raise ProjectError("This video route does not accept audio input.")
            if "reference_video" in roles and "end_image" in roles:
                raise ProjectError("This mode cannot combine reference video and end frame.")
            if len(refs) + len(elements) > (5 if "reference_video" in roles else 7):
                raise ProjectError("Too many references for Kling video.")
        ratio = params.get("aspect_ratio")
        choices = (
            ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9")
            if image
            else ("16:9", "9:16", "1:1")
        )
        if ratio is not None and ratio not in choices:
            raise ProjectError("The Kling model does not support this aspect ratio.")
        for ref in refs:
            width, height = ref["width"], ref["height"]
            if ref["role"] == "reference_video":
                if not ref.get("source_order"):
                    raise ProjectError(
                        "Kling needs an approved reference video from an earlier order on the same account."
                    )
                if (
                    ref["mime_type"] not in ("video/mp4", "video/quicktime")
                    or not 24 <= ref.get("fps", 0) <= 60
                    or not 3 <= ref.get("duration", 0) <= 15.5
                    or ref["size_bytes"] > 200 * 1024**2
                    or not (700 <= min(width, height) <= max(width, height) <= 4553)
                    or width * height > 8294400
                    or not 0.4 <= width / height <= 2
                ):
                    raise ProjectError(
                        "Unsupported reference video format, dimensions or duration."
                    )
            elif (
                ref["mime_type"] not in ("image/jpeg", "image/png")
                or ref["size_bytes"] > 10 * 1024**2
                or min(width, height) < 300
                or not 0.4 <= width / height <= 2.5
            ):
                raise ProjectError(
                    "Kling requires PNG or JPEG with at least 300 pixels per side, at most 10 MB and an aspect ratio from 2:5 to 5:2."
                )
            if ratio and ref["role"] in ("start_image", "end_image"):
                a, b = map(int, ratio.split(":"))
                if width * b != height * a:
                    raise ProjectError("Keyframe and requested aspect ratio do not match.")
        if "start_image" in roles and "end_image" in roles:
            a, b = (refs[roles.index(role)] for role in ("start_image", "end_image"))
            if a["width"] * b["height"] != a["height"] * b["width"]:
                raise ProjectError("Start and end frames must have the same aspect ratio.")
        if len(_prompt(request)) > 2500:
            raise ProjectError("Limit the Kling prompt including negative text to 2500 characters.")
        settings = {"resolution": opts.get("resolution", "1k" if image else "1080p")}
        if settings["resolution"] not in (("1k", "2k", "4k") if image else ("720p", "1080p", "4k")):
            raise ProjectError("Unsupported Kling resolution.")
        if ratio or not ({"start_image", "reference_video"} & set(roles)):
            settings["aspect_ratio"] = ratio or "16:9"
        if image:
            settings["result_type"] = "single"
        else:
            duration = params.get("duration_seconds", 5)
            if int(duration) != duration or not 3 <= duration <= 15:
                raise ProjectError("Kling video needs an integer duration of 3 to 15 seconds.")
            if opts.get("audio", "off") not in ("native", "off"):
                raise ProjectError("Kling audio must be native or off.")
            settings.update(
                duration=int(duration), audio=opts.get("audio", "off"), multi_shot=False
            )
        if ready:
            credential("kling", request["account"])
        return settings

    def prepare(self, request, inputs):
        # Kling erwartet Videos als URL. Nur das identische, beim ursprünglichen
        # Konto noch abrufbare Ergebnis verwenden. Der Link bleibt im Speicher.
        for i, ref in enumerate(request["resolved_inputs"]):
            if ref["role"] != "reference_video":
                continue
            source = ref["source_order"]
            original = self.status(request, source)
            for output in original.outputs:
                result_id = hashlib.sha256(
                    f"{source['reference']}/{output.key}".encode()
                ).hexdigest()
                if (
                    ref["candidate"] == "cand-" + result_id[:32]
                    and self.collect(output) == inputs[i]
                ):
                    inputs[i] = output.content
                    break
            else:
                raise ProjectError(
                    "Original reference video is no longer available or has changed."
                )

    def submit(self, request, order, inputs):
        if request.get("element"):
            return _element_submit(request, order, inputs)
        image = request["operation"] == "image.generate"
        route = "image-generation" if image else "omni-video"
        settings = dict(request["provider_parameters"])
        if image:
            settings["n"] = min(4, order["requested"])
        types = {
            "reference_image": "refer_image",
            "start_image": "first_frame",
            "end_image": "last_frame",
            "reference_video": "feature_video",
        }
        contents = [{"type": "prompt", "text": _prompt(request)}]
        for i, (ref, binary) in enumerate(zip(request["resolved_inputs"], inputs, strict=True), 1):
            contents.append(
                {
                    "type": types[ref["role"]],
                    "url": binary if isinstance(binary, str) else _encoded(binary),
                    "id": f"input_{i}",
                }
            )
        for i, element in enumerate(request.get("elements", []), 1):
            contents.append(
                {"type": "element", "element_id": element["element_id"], "id": f"element_{i}"}
            )
        body = dict(settings=settings, options={"external_task_id": order["reference"]})
        if request["model"] == "kling-4.5-preview":
            if inputs:
                route = "image-to-video"
                body["contents"] = contents
            else:
                route = "text-to-video"
                body["prompt"] = _prompt(request)
        else:
            body["contents"] = contents
        response = _send(request, f"/{route}/{request['model']}", body)
        if isinstance(response, Reply):
            return response
        item = _json(response[0])
        if not isinstance(item, dict) or item.get("external_id") not in (
            "",
            None,
            order["reference"],
        ):
            raise transport.TransportError("transfer")
        return _reply(item)

    def status(self, request, order):
        if request.get("element"):
            return _element_status(request, order)
        selector = (
            {"task_ids": order["job_id"]}
            if order.get("job_id")
            else {"external_task_ids": order["reference"]}
        )
        result, _ = transport.api("kling", request["account"], "/tasks?" + urlencode(selector))
        items = _json(result)
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise transport.TransportError("transfer")
        item = items[0]
        if order.get("job_id") and item.get("id") != order["job_id"]:
            raise transport.TransportError("transfer")
        if not order.get("job_id") and item.get("external_id") != order["reference"]:
            raise transport.TransportError("transfer")
        if item.get("external_id") not in ("", None, order["reference"]):
            raise transport.TransportError("transfer")
        return _reply(item)

    def collect(self, output):
        return transport.download(output.content)


def _element_submit(request, order, inputs):
    if request["operation"] == "element.create":
        path = "/v1/general/advanced-custom-elements"
        payload = dict(
            element_name=request["name"],
            element_description=request["description"],
            reference_type="image_refer",
            element_image_list={
                "frontal_image": _encoded(inputs[0]),
                "refer_images": [{"image_url": _encoded(i)} for i in inputs[1:]],
            },
            external_task_id=order["reference"],
            tag_list=[{"tag_id": request["provider_parameters"]["tag"]}],
        )
    else:
        path = "/v1/general/delete-advanced-elements"
        payload = {"element_id": request["element_id"]}
    response = _send(request, path, payload)
    if isinstance(response, Reply):
        return response
    data = _json(response[0])
    if not isinstance(data, dict) or not identifier(data.get("task_id")):
        raise transport.TransportError("transfer")
    if data.get("task_status") == "failed":
        return Reply("failed", data["task_id"])
    if request["operation"] == "element.delete" and data.get("task_status") == "succeed":
        return Reply("completed", data["task_id"], element_id=request["element_id"])
    return Reply("submitted", data["task_id"])


def _element_status(request, order):
    deleting = request["operation"] == "element.delete"
    if deleting and not order.get("job_id"):
        return Reply("submission_unknown")
    key = order.get("job_id", order["reference"])
    data = _json(
        transport.api("kling", request["account"], "/v1/general/advanced-custom-elements/" + key)[0]
    )
    if not isinstance(data, dict) or not identifier(data.get("task_id")):
        raise transport.TransportError("transfer")
    if order.get("job_id") and key != data["task_id"]:
        raise transport.TransportError("transfer")
    info = data.get("task_info", {})
    if not order.get("job_id") and (
        not isinstance(info, dict) or info.get("external_task_id") != key
    ):
        return Reply("submission_unknown")
    state = data.get("task_status")
    if state == "failed":
        return Reply("failed", data["task_id"])
    if state != "succeed":
        return Reply("running", data["task_id"])
    result = data.get("task_result")
    entries = result.get("elements", []) if isinstance(result, dict) else []
    if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
        raise transport.TransportError("transfer")
    row = entries[0]
    identity = str(row.get("element_id", ""))
    if not identity.isdigit() or row.get("status") != ("deleted" if deleting else "succeed"):
        raise transport.TransportError("transfer")
    return Reply("completed", data["task_id"], element_id=identity, usage=_usage(data))


class ElevenLabs:
    operations = frozenset({"speech.generate", "sound.generate", "music.generate"})
    models = {
        "speech": ("eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_v3"),
        "sound": ("eleven_text_to_sound_v2", "eleven_text_to_sound_v3"),
        "music": ("music_v1", "music_v2", "music_v2_5"),
    }

    def validate(self, request, *, ready):
        kind = request["kind"]
        if request["model"] not in self.models[kind]:
            raise ProjectError("Unsuitable ElevenLabs model.")
        if request["resolved_inputs"] or request.get("elements") or request["provider_parameters"]:
            raise ProjectError(
                "This ElevenLabs route does not support further inputs or provider parameters."
            )
        params = request["parameters"]
        _subset(
            params,
            {"speech": (), "music": ("duration_seconds",), "sound": ("duration_seconds", "loop")}[
                kind
            ],
        )
        duration = params.get("duration_seconds")
        settings = {}
        if kind == "speech":
            if not identifier(request["external_voice_id"]):
                raise ProjectError("Invalid voice ID.")
            if not 1 <= len(request["spoken_text"]) <= 5000:
                raise ProjectError("Limit speech text to 5000 characters.")
            if "negative_text" in request["prompt_snapshot"]:
                raise ProjectError("Speech jobs do not support negative text.")
        elif kind == "sound":
            if duration is not None and not 0.5 <= duration <= 30:
                raise ProjectError("Sound effects require 0.5 to 30 seconds.")
            if len(_prompt(request)) > 450:
                raise ProjectError("Limit sound prompts to 450 characters.")
            settings.update(params)
        elif duration is not None:
            if not 3 <= duration <= 600 or not (duration * 1000).is_integer():
                raise ProjectError(
                    "Specify music length in whole milliseconds from 3 to 600 seconds."
                )
            settings["music_length_ms"] = int(duration * 1000)
        fmt = request.get("output_format") or "wav"
        fmt = {"wav": "wav_44100", "mp3": "mp3_44100_128"}.get(fmt, fmt)
        if fmt not in ("wav_44100", "mp3_44100_128", "mp3_44100_192", "wav_48000", "mp3_48000_192"):
            raise ProjectError("Unsupported audio format.")
        if ready:
            credential("elevenlabs", request["account"])
        return {"output_format": fmt, **settings}

    def submit(self, request, order, inputs):
        kind = request["kind"]
        settings = dict(request["provider_parameters"])
        fmt = settings.pop("output_format")
        payload = {"model_id": request["model"], **settings}
        if kind == "speech":
            route = "text-to-speech/" + request["external_voice_id"]
            payload["text"] = request["spoken_text"]
        elif kind == "sound":
            route = "sound-generation"
            payload["text"] = _prompt(request)
        else:
            route = "music"
            payload["prompt"] = _prompt(request)
        response = _send(request, "/v1/" + route + "?" + urlencode({"output_format": fmt}), payload)
        if isinstance(response, Reply):
            return response
        content, headers = response
        usage = {}
        if headers.get("character-cost") is not None:
            usage["characters"] = headers.get("character-cost")
        key = headers.get("request-id")
        return Reply(
            "completed", key if identifier(key) else None, [Result("audio", content)], usage
        )

    def status(self, request, order):
        # Synchrone Antwort verloren. Ohne eindeutigen Beleg niemals neu bestellen.
        return Reply("submission_unknown")

    def collect(self, output):
        return output.content
