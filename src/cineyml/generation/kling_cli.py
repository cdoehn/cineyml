"""Explicit developer API requests and the separately authenticated Kling app CLI."""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from ..assets import Catalog
from ..project.data import Field, ProjectError
from ..project.loader import open_project
from ..project.paths import resolve
from . import transport
from .adapters import identifier, protected
from .kling_routes import ENDPOINTS
from .ledger import locked
from .model import Production
from .providers import _prompt

READ = {
    "who_am_i",
    "tool_list",
    "account",
    "query_tasks",
    "element_list",
    "element_get",
    "motion_library_list",
    "voice_list",
}
APP_TOOLS = READ | {
    "element_create",
    "element_update",
    "element_delete",
    "text_to_image",
    "image_to_image",
    "image_to_video",
    "text_to_video",
    "omni_ref_video",
    "draft_to_final_video",
    "motion_control",
    "text_to_audio",
    "audio_edit",
}
APP_OPTIONS = {
    "model",
    "prompt",
    "aspect_ratio",
    "duration",
    "resolution",
    "imageCount",
    "prompt_mode",
    "source_work",
    "tools",
    "quality",
    "mode",
    "sound",
    "audio_enabled",
    "negative_prompt",
    "cfg_scale",
    "seed",
    "format",
    "workRef",
}
QUERIES = {"/account/billing/balance", "/account/billing/package", "/tasks", "/solutions"}
CREDENTIAL = re.compile(
    r"token|authorization|cookie|password|signature|secret|api[_-]?key|access[_-]?key",
    re.I,
)


def _asset(project, key):
    if not isinstance(key, str):
        raise ProjectError("Expected an asset ID.")
    catalog = Catalog(project)
    asset = catalog.get_asset(key)
    if "approval" not in asset.value:
        raise ProjectError("Kling inputs require approved media.")
    candidate = catalog.get_candidate(key, asset["approval"]["candidate"])
    candidate.verify()
    return candidate


def _expand(project, value, app=False):
    if isinstance(value, list):
        return [_expand(project, v, app) for v in value]
    if not isinstance(value, dict):
        return value
    if set(value) == {"$prompt"}:
        key = Field(value["$prompt"], "request").text()
        prompt = Production(project).entry("prompt", key).value
        if prompt.get("subjects"):
            raise ProjectError("Use a managed job or app prompt for subjects.")
        text = _prompt(dict(prompt_snapshot=prompt))
        if protected(text) != text:
            raise ProjectError("Credentials are not allowed in prompts.")
        return text
    if set(value) == {"$asset"}:
        ref = _asset(project, value["$asset"])
        if app:
            return str(ref.path)
        return base64.b64encode(ref.path.read_bytes()).decode("ascii")
    if any(CREDENTIAL.search(key) for key in value):
        raise ProjectError("Credentials must stay outside the request.")
    return {k: _expand(project, v, app) for k, v in value.items()}


def _clean(data):
    if isinstance(data, list):
        return [_clean(v) for v in data]
    if isinstance(data, dict):
        return {
            key: _clean(value)
            for key, value in data.items()
            if not CREDENTIAL.search(key) and not re.search(r"https?://", key, re.I)
        }
    if isinstance(data, str):
        if re.search(r"(?i)(authorization|cookie|bearer)\s*[: ]", data):
            return "[redacted]"
        return protected(re.sub(r"https?://[^\s]+", "[remote media]", data, flags=re.I))
    return data


def _read_json(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result

    doc = json.loads(raw, object_pairs_hook=unique)
    json.dumps(doc, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return doc


def _parse(raw):
    try:
        data = _read_json(raw)
        text = json.dumps(data, ensure_ascii=False)
        if not isinstance(data, dict) or protected(text) != text:
            raise ValueError
        return data
    except (ValueError, TypeError, RecursionError) as exc:
        raise ProjectError("Use a JSON object without secrets.") from exc


def _app_command(project, tool, data):
    if tool not in APP_TOOLS:
        raise ProjectError("Unknown Kling app tool.")
    from .kling_subjects import app_bindings, app_edit

    if tool in ("element_create", "element_update", "element_delete"):
        return app_edit(project, tool, data)
    result = [tool, "--quiet"]
    if tool in ("query_tasks", "element_get"):
        if not identifier(data.get("id")) or data["id"].startswith("-"):
            raise ProjectError("Set id to a valid generation or element ID.")
        result.append(data["id"])
    elif "id" in data:
        raise ProjectError("id requires query_tasks or an element command.")
    for name, value in data.items():
        if name == "id":
            continue
        if name == "elements" and tool == "omni_ref_video":
            result.extend(["--elements", app_bindings(value, data.get("prompt"))])
            continue
        if name == "inputs":
            if tool in READ or not isinstance(value, list):
                raise ProjectError("Expected a list of app inputs for generation.")
            for item in value:
                if (
                    not isinstance(item, dict)
                    or set(item) != {"slot", "asset"}
                    or not identifier(item["slot"])
                ):
                    raise ProjectError("Each app input needs a slot and an asset ID.")
                path = _asset(project, item["asset"]).path
                result.extend(["--input", item["slot"] + "=" + str(path)])
            continue
        if name not in APP_OPTIONS:
            raise ProjectError(
                "Unsupported app option. Check live app models or use the developer API."
            )
        if name == "prompt":
            value = _expand(project, value, True)
        if (
            type(value) not in (str, int, float, bool)
            or str(value).startswith("-")
            or "\0" in str(value)
        ):
            raise ProjectError("Expected a scalar app argument without an option prefix.")
        if name not in ("prompt", "negative_prompt") and not re.fullmatch(
            r"[\w.:,]+(?:-[\w.:,]+)*", str(value)
        ):
            raise ProjectError("Expected a simple option value.")
        result.extend(["--" + name, str(value) if type(value) is not bool else str(value).lower()])
    return result


class AppUnavailable(ProjectError):
    """The executable is missing. Nothing was submitted."""


def _app(command):
    executable = shutil.which("kling")
    if not executable:
        raise AppUnavailable("Install the official Kling CLI and log in separately.")
    with TemporaryDirectory() as work:
        try:
            proc = subprocess.run(
                [str(Path(executable).absolute()), *command],
                cwd=work,
                env={
                    **{k: v for k, v in os.environ.items() if not k.startswith("CINEYML_")},
                    "KLING_NONINTERACTIVE": "1",
                },
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=180,
                check=True,
            )
            return _read_json(proc.stdout)
        except (ValueError, RecursionError, subprocess.SubprocessError, OSError) as exc:
            raise ProjectError(
                "No confirmed Kling CLI result. Check login and task history before retrying."
            ) from exc


def _api(project, args, data):
    method, path = args.method, args.path
    if (method, path) not in ENDPOINTS:
        raise ProjectError("Unknown route. See kling endpoints.")
    if ("{id}" in path) != (args.id is not None) or args.id is not None and not identifier(args.id):
        raise ProjectError("Use --id ID exactly once for a route containing {id}.")
    if args.id:
        path = path.replace("{id}", args.id)
    if method == "GET" and args.data:
        raise ProjectError("GET accepts --query instead of --data.")
    if not re.fullmatch("[a-z][a-z0-9-]{0,62}", args.account):
        raise ProjectError("Invalid account ID.")
    if args.submit and re.search(r"/(delete|clear)-", path) and args.confirm != args.account:
        raise ProjectError("Confirm a destructive request with --confirm ACCOUNT.")
    query = []
    for field in args.query:
        name, sep, value = field.partition("=")
        if (
            not sep
            or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
            or CREDENTIAL.search(name)
            or name.lower() == "key"
            or protected(value) != value
        ):
            raise ProjectError("Use --query NAME=VALUE without credentials.")
        query.append((name, value))
    if query:
        path += "?" + urlencode(query)
    body = _expand(project, data) if method == "POST" else None
    if not args.submit:
        return dict(
            dry_run=True,
            method=method,
            route=args.path,
            account=args.account,
            query_keys=[k for k, _ in query],
            fields=list(data),
        )
    raw, _ = transport.api("kling", args.account, path, body)
    try:
        reply = _read_json(raw)
    except (ValueError, RecursionError) as exc:
        raise ProjectError(
            "Invalid Kling API response. Check task status before retrying."
        ) from exc
    if not isinstance(reply, dict) or reply.get("code", 0) not in (0, "0"):
        raise ProjectError(
            "Kling did not confirm the operation. Check task status before retrying."
        )
    return reply


def _selector(args, data):
    if not args.submit:
        raise ProjectError("--collect needs an explicit submitted task query.")
    if args.action == "app":
        if args.tool == "query_tasks":
            return "app", data.get("id")
    elif args.method == "GET":
        if args.path.endswith("/{id}") and args.id:
            return "task_id", args.id
        if args.path in ("/tasks", "/solutions") and len(args.query) == 1:
            key, _, value = args.query[0].partition("=")
            if key in ("task_ids", "external_task_ids") and identifier(value):
                return ("id" if key == "task_ids" else "external_id"), value
    raise ProjectError("--collect requires a query for one specific task.")


def _single(value):
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    raise ProjectError("Import requires exactly one completed media result.")


def _result(reply, selector, kind):
    # Accept only final media on the requested task. Inputs can contain URLs too.
    field, expected = selector
    if field == "app":
        item = reply.get("body", reply) if isinstance(reply, dict) else reply
        if isinstance(item, list):
            item = _single(item)
        if not isinstance(item, dict) or str(item.get("status", "")).lower() not in (
            "completed",
            "succeeded",
            "success",
            "succeed",
        ):
            raise ProjectError("No completed app task.")
        if str(item.get("generationId", expected)) != expected:
            raise ProjectError("Unexpected app task ID.")
        return _single(item.get("works")).get("url")
    value = reply.get("data")
    item = _single(value) if isinstance(value, list) else value
    if not isinstance(item, dict) or item.get(field) != expected:
        raise ProjectError("Unexpected developer task ID.")
    if field == "task_id":
        result = item.get("task_result")
        if item.get("task_status") != "succeed" or not isinstance(result, dict):
            raise ProjectError("No completed developer task.")
        group = {"image": "images", "video": "videos"}.get(kind, "audios")
        media = _single(result.get(group))
        if group == "audios":
            return media.get("url_wav") or media.get("url_mp3") or media.get("url")
        return media.get("url")
    if item.get("status") != "succeeded":
        raise ProjectError("No completed developer task.")
    return _single(item.get("outputs")).get("url")


def _collect(project, reply, asset, selector):
    with locked(project):
        catalog = Catalog(project)
        target = catalog.get_asset(asset)
        content = transport.download(_result(reply, selector, target["kind"].text()))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "media"
            path.write_bytes(content)
            return catalog.add(asset, path)


def execute(args):
    if args.action == "endpoints":
        rows = [dict(method=m, path=p) for m, p in sorted(ENDPOINTS) if args.match in p]
        if args.json:
            print(json.dumps(rows))
        else:
            for r in rows:
                print(r["method"], r["path"])
        return 0
    project = open_project(args.project)
    raw = (
        sys.stdin.buffer.read()
        if args.data == "-"
        else resolve(project.root, Field(args.data, "kling", "data")).read_bytes()
        if args.data
        else b"{}"
    )
    data = _parse(raw)
    app = args.action == "app"
    read = args.tool in READ if app else args.method == "GET" or args.path in QUERIES
    if args.collect is not None:
        selector = _selector(args, data)
        Catalog(project).get_asset(args.collect)
    if args.submit and not read and Production(project).budget:
        raise ProjectError(
            "A project budget is active. Use a managed generation job for paid work."
        )
    if app:
        from .kling_subjects import app_subjects, identity

        if args.tool in ("element_delete", "element_update") and args.submit:
            eid = identity(data.get("id"))
            if args.confirm != f"{args.account}:{eid}":
                raise ProjectError("Confirm changes with --confirm ACCOUNT:ELEMENT-ID.")
        if (
            args.max_elements is not None
            and args.max_elements < 0
            or args.max_references is not None
            and args.max_references < 1
        ):
            raise ProjectError("Invalid reference or element limit.")
        data, options, selection = app_subjects(project, args.tool, data, args)
        command = _app_command(project, args.tool, data) + options
        report = (
            _app(command) if args.submit else dict(dry_run=True, tool=args.tool, fields=list(data))
        )
        if selection and not args.submit:
            report["subject_plan"] = selection
    else:
        report = _api(project, args, data)
    if not isinstance(report, (dict, list)):
        raise ProjectError("Invalid provider response.")
    if args.collect is not None:
        report = dict(
            candidate=_collect(project, report, args.collect, selector), asset=args.collect
        )
    print(
        protected(json.dumps(_clean(report), ensure_ascii=False, indent=None if args.json else 2))
    )
    return 0


def register(commands):
    group = commands.add_parser(
        "kling",
        prog="cineyml kling",
        syntax="COMMAND",
        description="Inspect Kling endpoints or make explicit developer or app requests.",
    )
    actions = group.add_subparsers(dest="action", required=True)
    endpoints = actions.add_parser(
        "endpoints",
        prog="cineyml kling endpoints",
        syntax="[--match TEXT] [--json]",
        description="List supported developer API method and path templates offline.",
    )
    endpoints.options.add_argument(
        "--match", default="", metavar="TEXT", help="Filter by a case-sensitive path fragment."
    )
    common = " [--data PATH] [--dry-run | --submit] [--collect ASSET] [--json]"
    api = actions.add_parser(
        "api",
        prog="cineyml kling api",
        syntax="METHOD ROUTE [--query NAME=VALUE] [--id ID] [--account ACCOUNT] [--confirm ACCOUNT]"
        + common,
        description="Prepare a developer API request. Sending requires --submit and may incur charges.",
    )
    api.add_argument("method", choices=("GET", "POST"))
    api.add_argument("path")
    api.options.add_argument(
        "--id", metavar="ID", help="Substitute a task ID for the literal {id} placeholder."
    )
    api.options.add_argument(
        "--account",
        default="default",
        metavar="ACCOUNT",
        help="Developer credential alias. Defaults to default.",
    )
    api.options.add_argument(
        "--query",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="Append an encoded query parameter. Repeat for more.",
    )
    api.options.add_argument(
        "--confirm",
        metavar="ACCOUNT",
        help="Repeat the account name to permit a destructive submission.",
    )
    app = actions.add_parser(
        "app",
        prog="cineyml kling app",
        syntax="TOOL" + common,
        description="Use the separately logged-in official Kling CLI. Generation spends app credits.",
    )
    app.add_argument("tool", choices=sorted(APP_TOOLS))
    from .kling_subjects import register as register_elements

    register_elements(actions)
    app.syntax += " [--account ACCOUNT] [--confirm ACCOUNT:ID] [--subject-mode MODE] [--max-references N] [--max-elements N]"
    app.options.add_argument(
        "--account",
        default="default",
        help="Private subject namespace for the current app login. Default default. Does not change the login.",
    )
    app.options.add_argument(
        "--confirm",
        metavar="ACCOUNT:ID",
        help="Confirm element_update or element_delete with the account alias and element ID.",
    )
    app.options.add_argument(
        "--subject-mode",
        dest="subject_mode",
        choices=["auto", "elements", "images", "text"],
        default="auto",
        help="Auto prefers bound elements, then images on supported routes, then text. Require a single method with elements, images or text.",
    )
    app.options.add_argument(
        "--max-references",
        type=int,
        metavar="N",
        help="Lower the combined subject and input limit for the selected model.",
    )
    app.options.add_argument(
        "--max-elements",
        type=int,
        metavar="N",
        help="Declare the model element limit for Omni reference video. Zero disables elements.",
    )
    for p in (api, app):
        p.options.add_argument(
            "--data",
            metavar="PATH",
            help="JSON object in a project file, or - for stdin. Default is an empty object.",
        )
        group = p.options.add_mutually_exclusive_group()
        group.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview method and field names offline. This is the default.",
        )
        group.add_argument(
            "--submit",
            action="store_true",
            help="Send one request. Check remote history before repeating it.",
        )
        p.options.add_argument(
            "--collect",
            metavar="ASSET",
            help="Import one completed result by task ID as an unapproved candidate. Prefer WAV for audio.",
        )
    for p in (api, app, endpoints):
        p.set_defaults(handler=execute)
        p.options.add_argument(
            "--json",
            action="store_true",
            help="Write compact JSON, with credentials and links redacted in provider reports.",
        )
