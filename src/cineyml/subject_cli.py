"""Film-first CLI. Only the selected adapter knows provider types and identifiers."""

from contextlib import nullcontext
from dataclasses import asdict

from .commands import emit, group, leaf
from .generation.ledger import locked
from .generation.model import Production
from .project.data import ProjectError
from .project.loader import open_project
from .subjects import Bindings, Library, provider, provider_adapters, scope_for


def register(commands):
    from .sheet_cli import SELECTORS

    root = group(
        commands, "subject", "Manage reusable film subjects separately from provider accounts."
    )
    entry = ("entry", "ENTRY", "Stable local bible entry ID.")
    optional = ("entry", "[ENTRY]", "One bible ID. Omit for all entries and states.")
    state = ("--state STATE", "Choose a state of the entry. Default is the base entry.")
    scope = [
        (
            "--provider NAME",
            "Provider adapter. Default kling.",
            dict(choices=sorted(provider_adapters()), default="kling"),
        ),
        (
            "--via MODE",
            "App library or separate developer API. Default app.",
            dict(choices=["app", "api"], default="app"),
        ),
        (
            "--account NAME",
            "Private account alias, default default. Use a distinct alias for each login.",
            dict(default="default"),
        ),
    ]
    send = [
        ("--dry-run", "Plan offline without writing or contacting a provider. Default."),
        ("--submit", "Send the requested operation. Creating elements may cost credits."),
    ]
    targets = [state, ("--prompt ID", "Select only subjects used in this prompt."), *scope]
    leaf(root, "list", "List local film subjects, types and states offline.", "--json", execute)
    leaf(
        root,
        "show",
        "Show a film subject, effective references and fingerprint.",
        "ship --state flying",
        execute,
        [entry],
        [state, *SELECTORS],
    )
    leaf(
        root,
        "status",
        "Inspect account-specific bindings without remote calls.",
        "--provider kling",
        execute,
        [optional],
        [*targets, ("--history", "Include previous versions for this account.")],
    )
    leaf(
        root,
        "bind",
        "Verify and attach an existing element to this local version.",
        "ship --external-id 42 --dry-run",
        execute,
        [entry],
        [
            state,
            *scope,
            (
                "--external-id ID",
                "Provider element ID, distinct from a task ID.",
                dict(required=True),
            ),
            ("--page N", "Developer library page starting at one.", dict(type=int, default=1)),
            *send,
        ],
    )
    leaf(
        root,
        "sync",
        "Create missing versions or query pending API tasks. Never overwrite an earlier design.",
        "ship --state flying --dry-run",
        execute,
        [optional],
        [
            *targets,
            ("--name TEXT", "External name for one entry. Does not rename the film subject."),
            ("--description TEXT", "Provider description for one entry."),
            ("--tag TAG", "Use a tag from the current provider catalog."),
            (
                "--image MEDIA",
                "Choose two to four referenced image IDs in order, repeating this option. The first is the cover. Defaults to all distinct images.",
                dict(action="append"),
            ),
            (
                "--video MEDIA",
                "Explicitly use one referenced video instead of images. May also capture a voice.",
            ),
            *send,
        ],
    )


def execute(args):
    project = open_project(args.project, getattr(args, "cut", None))
    op = args.operation.split()[-1]
    library = Library(project)
    if op == "list":
        return emit(
            args,
            [
                dict(entry=k, kind=v.value["kind"], states=list(v.value.get("states", {})))
                for k, v in library.entries.items()
            ],
        )
    if op == "show":
        from .sheet_cli import show, state_for
        from .sheets import collect

        if args.sheet:
            return show(library, args, "show")
        if args.view or args.draft or args.revision is not None:
            raise ProjectError("Choose --sheet first.")
        state = state_for(project, args.entry, args)
        data = asdict(library.get(args.entry, state))
        data["character_sheets"] = collect(
            library.catalog, library.entries[args.entry], state, entries=library.entries
        )
        return emit(args, data)
    model = Production(project)
    selected = library.choose(args.entry, args.state, getattr(args, "prompt", None), model)
    scope = scope_for(args.provider, args.via, args.account)
    adapter = provider(scope.provider)
    bindings = Bindings(project, scope)
    if op == "status":
        report = []
        for sub in selected:
            row = bindings.status(sub)
            if args.history:
                row["history"] = bindings.history(sub)
            report.append(row)
        return emit(args, report)
    if args.submit and args.dry_run:
        raise ProjectError("Choose --submit or --dry-run.")
    if (
        op == "sync"
        and not args.entry
        and any((args.name, args.description, args.tag, args.video, args.image))
    ):
        raise ProjectError("Choose one entry to override external fields.")
    with (
        locked(project) if args.submit else nullcontext(),
        bindings.locked() if args.submit else nullcontext(),
    ):
        if op == "bind":
            sub = selected[0]
            key = adapter.identity(args.external_id)
            if not args.submit:
                return emit(args, dict(dry_run=True, external_id=key, **bindings.key(sub)))
            remote = adapter.get(scope, key, page=args.page)
            if any(
                r["fingerprint"] != sub.fingerprint and r.get("external_id") == key
                for r in bindings.history(sub)
            ):
                raise ProjectError(
                    "That element belongs to an earlier version. Create a new element."
                )
            previous = bindings.current(sub)
            if not previous or any(previous.get(k) != v for k, v in remote.items()):
                previous = bindings.record(sub, **remote)
            return emit(args, previous)
        plans = []
        for sub in selected:
            existing = bindings.current(sub)
            status = existing["status"] if existing else "missing"
            action = {"bound": "reuse", "uncertain": "reconcile", "pending": "poll"}.get(
                status, "create"
            )
            item = dict(**bindings.key(sub), action=action, fingerprint=sub.fingerprint)
            if action == "create":
                item.update(adapter.proposed(sub, scope, args))
                if item["reason"]:
                    item["action"] = "unavailable"
            plans.append(item)
        if args.submit:
            if any(r["action"] == "unavailable" for r in plans):
                raise ProjectError(
                    "Some subjects cannot be created. Review --dry-run or choose one entry."
                )
            if model.budget and any(r["action"] == "create" for r in plans):
                raise ProjectError("A project budget is active. Bind an existing element.")
            if any(r["action"] == "reconcile" for r in plans):
                raise ProjectError(
                    "Unconfirmed submission. Check the provider library and use subject bind before retrying."
                )
            for sub, item in zip(selected, plans, strict=True):
                previous = bindings.current(sub)
                if item["action"] == "poll":
                    previous.update(adapter.refresh(scope, previous))
                    bindings.save()
                elif item["action"] == "create":
                    previous = adapter.create(project, bindings, sub, item)
                elif item["action"] == "reuse" and scope.via == "app":
                    adapter.verify(scope, previous)
                item["binding"] = previous
        emit(
            args,
            dict(
                dry_run=not args.submit,
                subjects=plans,
                creations=sum(p["action"] == "create" for p in plans),
            ),
        )
        return int(
            args.submit and any((r.get("binding") or {}).get("status") == "failed" for r in plans)
        )
