"""Read-only Kling task collection. Never include provider URLs in results."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from ..assets import _now
from ..generation import kling_cli, transport
from ..generation.adapters import identifier
from ..generation.ledger import Ledger
from ..project.data import ProjectError
from .cli import ingest
from .connection import check_name
from .objects import scratch


def _tasks(source, task, page):
    if task and (not identifier(task) or task.startswith("-")):
        raise ProjectError("Invalid task ID.")
    if source["via"] == "app":
        if not task:
            raise ProjectError("App history is limited to known task IDs. Supply --task ID.")
        reply = kling_cli._app(["query_tasks", "--quiet", task])
        data = reply.get("body", reply) if isinstance(reply, dict) else reply
    else:
        route = source["route"]
        if (
            ("GET", route) not in kling_cli.ENDPOINTS
            or ("GET", route + "/{id}") not in kling_cli.ENDPOINTS
            and route != "/tasks"
        ):
            raise ProjectError("Use a supported developer task route.")
        if page <= 0:
            raise ProjectError("Use positive page numbers.")
        if route == "/tasks" and task:
            route += "?" + urlencode({"task_ids": task})
        elif task:
            from urllib.parse import quote

            route += "/" + quote(task, safe="")
        else:
            route += "?" + urlencode({"pageNum": page, "pageSize": 100})
        raw, _ = transport.api("kling", source["account"], route)
        data = kling_cli._read_json(raw).get("data")
    result = {}
    for item in data if isinstance(data, list) else [data]:
        if not isinstance(item, dict):
            raise ProjectError("Invalid Kling task response.")
        key = str(item.get("generationId") or item.get("task_id") or item.get("id") or "")
        if not identifier(key) or task and key != task:
            raise ProjectError("Unexpected Kling task ID.")
        status = str(item.get("status", item.get("task_status"))).lower()
        outputs = []
        if status in ("succeed", "succeeded", "success", "completed"):
            contents = item.get("task_result") or {}
            works = (
                item.get("works")
                or item.get("outputs")
                or [
                    row for kind in ("videos", "images", "audios") for row in contents.get(kind, [])
                ]
            )
            for row in works:
                if not isinstance(row, dict):
                    raise ProjectError("Invalid Kling result.")
                outputs.append(row.get("url") or row.get("url_wav") or row.get("url_mp3"))
        result[key] = (status, outputs)
    return result


def collect(project, reg, args):
    action = args.operation.split()[-1]
    name = check_name(args.from_source if action == "import" else args.alias)
    if action == "add":
        reg.sources[name] = dict(via=args.via, account=check_name(args.account), route=args.route)
        reg.save()
        return dict(source=name, via=args.via)
    if name not in reg.sources:
        raise ProjectError("Unknown source. Use cineyml media source add.")
    source = reg.sources[name]
    if action in ("show", "import") and not args.task:
        raise ProjectError("Use --task ID.")
    if action == "import" and (
        args.file
        or args.from_volume
        or args.from_inbox
        or args.result is not None
        and args.all_results
    ):
        raise ProjectError("Choose one source and one result selector.")
    jobs = {
        task: r["target_asset"]
        for r in Ledger(project).all()
        if r.get("adapter") == "kling"
        for task in r["provider_job_ids"]
    }
    private = reg.policy.setdefault("kling_tasks", {}).setdefault(name, {})
    jobs.update({task: row.get("asset") for task, row in private.items()})
    if not args.submit or getattr(args, "dry_run", False):
        return dict(dry_run=True, known=sorted(jobs), task=args.task, results=None)
    keys = (
        [args.task]
        if args.task
        else sorted(jobs)
        if action == "sync" or args.project_only or source["via"] == "app"
        else [None]
    )
    results = []
    for key in keys:
        for task, (status, urls) in _tasks(source, key, getattr(args, "page", 1)).items():
            report = dict(task=task, status=status, results=len(urls), imports=[])
            results.append(report)
            if action in ("scan", "show"):
                continue
            if not urls:
                if action == "sync":
                    continue
                raise ProjectError("No completed results.")
            if (
                action == "import"
                and not args.all_results
                and args.result is None
                and len(urls) > 1
            ):
                raise ProjectError("Use --result N or --all-results.")
            indexes = (
                range(1, len(urls) + 1)
                if action == "sync" or args.all_results
                else [args.result if args.result is not None else 1]
            )
            state = private.setdefault(
                task, dict(asset=getattr(args, "asset", None) or jobs.get(task), results={})
            )
            reg.save()
            for index in indexes:
                if not 1 <= index <= len(urls):
                    raise ProjectError("Result index outside this task.")
                old = state["results"].get(str(index))
                if old and getattr(args, "missing", False):
                    from .objects import record

                    if record(project, old["id"])["sha256"] != old["sha256"]:
                        raise ProjectError("Mapped Kling result was modified.")
                    continue
                mid = (
                    "kling-"
                    + hashlib.sha256(f"{source['via']}/{task}/{index}".encode()).hexdigest()[:32]
                )
                if old:
                    mid = old["id"]
                if getattr(args, "id", None):
                    mid = args.id + (f"-{index}" if len(indexes) > 1 else "")
                from argparse import Namespace

                options = Namespace(
                    **{
                        **dict(
                            server=None,
                            only_volume=None,
                            prefer_volume=None,
                            setup=False,
                            dry_run=False,
                            asset=state["asset"],
                        ),
                        **vars(args),
                    }
                )

                options.asset = options.asset or state["asset"]

                def download(stream):
                    transport.download(urls[index - 1], dest=stream)

                try:
                    result = _archive(project, reg, options, mid, old, download)
                except transport.TransportError as error:
                    if error.code != "denied":
                        raise
                    _, renewed = _tasks(source, task, 1)[task]
                    if len(renewed) != len(urls):
                        raise ProjectError("Kling result count changed.") from error
                    urls = renewed
                    result = _archive(project, reg, options, mid, old, download)
                digest = project.dictionary[mid]["sha256"]
                state["results"][str(index)] = dict(id=mid, sha256=digest, archived_at=_now())
                reg.save()
                report["imports"].append(result)
    return dict(tasks=results, history="known_ids" if source["via"] == "app" else "api")


def _archive(project, reg, options, mid, old, download):
    from ..assets import Catalog
    from ..media import fingerprint, probe
    from .streaming import relay

    check_name(mid)
    if old and old["id"] != mid:
        raise ProjectError("Result identity changed. Existing media was retained.")
    if (
        options.only_volume
        and options.server
        and not options.only_volume.startswith(options.server + "/")
    ):
        raise ProjectError("Incompatible targets.")
    if options.setup:
        if not options.server:
            raise ProjectError("--setup needs --server.")
        reg.setup(options.server)
    catalog = Catalog(project)
    if options.asset:
        catalog.get_asset(options.asset)
    expected = old["sha256"] if old else project.dictionary.get(mid, {}).get("sha256")
    placement = dict(only=options.only_volume or options.server, prefer=options.prefer_volume)
    stored = relay(reg, placement, mid, expected, download)
    if stored:
        return ingest(project, reg, options, None, mid, mid, stored=stored)
    with TemporaryDirectory(dir=scratch(project)) as work:
        path = Path(work) / "source"
        with path.open("wb") as stream:
            download(stream)
        probe(path)
        if expected and fingerprint(path)[1] != expected:
            raise ProjectError("Result identity changed. Existing media was retained.")
        return ingest(project, reg, options, path, mid, mid)
