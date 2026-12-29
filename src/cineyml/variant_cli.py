"""Small transactional edits to named output formats."""

import copy
from fractions import Fraction

from . import edit, framing, variants
from .commands import emit, group, leaf
from .cut import arrange, boundary
from .generation.ledger import locked
from .project.data import ProjectError
from .project.loader import open_project
from .sources import resolve_clips


def register(commands):
    root = group(commands, "variant", "Compose multiple outputs from one cut and its shared audio.")
    key = [("name", "ID", "Output format ID.")]
    dry = ("--dry-run", "Validate the diff without saving it.")
    cut = ("--cut ID", "Choose a cut. Default main.")
    shot = ("--shot ID", "Target a shot definition. For comparison, give its occurrence ID.")
    target = [shot, ("--occurrence ID", "Target only a named occurrence instead of --shot."), dry]
    required = dict(required=True, type=int)
    leaf(root, "list", "List named output formats.", "--json", execute)
    leaf(
        root,
        "add",
        "Create a shared canvas and optional default.",
        "phone --width 1080 --height 1920",
        execute,
        key,
        [
            ("--width PX", "Even canvas width.", required),
            ("--height PX", "Even canvas height.", required),
            (
                "--fit MODE",
                "Use cover (default) or contain.",
                dict(default="cover", choices=["cover", "contain"]),
            ),
            ("--background RGB", "Six RGB hex digits for contain."),
            ("--profile ID", "Default encoding profile for this format."),
            ("--default", "Use this format for unqualified renders."),
            dry,
        ],
    )
    leaf(
        root,
        "show",
        "Show overrides and optionally resolve every occurrence.",
        "phone --resolved --json",
        execute,
        key,
        [
            cut,
            ("--resolved", "Resolve the full input, provenance and local frame zero."),
            ("--draft", "Inspect selected previews instead of approved alternatives."),
        ],
    )
    leaf(
        root,
        "frame",
        "Set the crop for the original or the chosen take.",
        "phone --shot tower --focus 0.25,0.5",
        execute,
        key,
        [
            *target,
            ("--rect X,Y,W,H", "Static oriented rectangle. Default normalized units."),
            (
                "--units UNIT",
                "Use pixels or normalized units with --rect.",
                dict(choices=["pixels", "normalized"]),
            ),
            ("--focus X,Y", "Normalized focus pair. Clamped to the image."),
            ("--at FRAME", "Append or update a local point, e.g. 24f. Omit for a static focus."),
            ("--zoom RATIO", "Cover zoom from 1 to 32.", dict(type=float)),
            (
                "--easing MODE",
                "Arrival interpolation. Default linear.",
                dict(choices=["linear", "hold", "ease_in_out"]),
            ),
            ("--alternate", "Frame a new revision of the selected alternate."),
        ],
    )
    leaf(
        root,
        "source",
        "Select a new alternate. Preview before local approval.",
        "phone --shot tower --media tower-tall",
        execute,
        key,
        [
            *target,
            ("--media ID", "Portable media ID."),
            ("--asset ID", "Visual asset ID. Defaults to its approved candidate."),
            ("--candidate ID", "Specific asset candidate."),
            ("--start SECONDS", "Video source offset in seconds.", dict(type=float)),
            (
                "--policy MODE",
                "Reject short videos (trim) or freeze the last frame (hold).",
                dict(choices=["trim", "hold"]),
            ),
            ("--audio", "Use this take's embedded audio instead of the original video audio."),
        ],
    )
    leaf(
        root,
        "select",
        "Recall a saved alternate for preview.",
        "phone --shot tower --revision 1",
        execute,
        key,
        [*target, ("--revision N", "One-based saved take number.", required)],
    )
    leaf(
        root,
        "approve",
        "Approve only this format's selected take.",
        "phone --shot tower",
        execute,
        key,
        target,
    )
    leaf(
        root,
        "reset",
        "Restore inheritance or remove an override.",
        "phone --shot tower --inherit-source",
        execute,
        key,
        [
            *target,
            (
                "--inherit-source",
                "Keep saved framing and alternate history. Inherit the parent source.",
            ),
            ("--original", "Use the original shot even if its parent has a replacement."),
            ("--remove", "Delete the override and its local history."),
        ],
    )
    leaf(
        root,
        "compare",
        "Compare the full input and composed frame in offline HTML.",
        "--variants wide,phone --shot tower --guides",
        execute,
        options=[
            cut,
            shot,
            ("--variants IDS", "Comma-separated formats. Default all."),
            ("--frame N", "Zero-based local frame. Default 0.", dict(type=int)),
            ("--time SECONDS", "Local time in seconds, instead of --frame."),
            ("--guides", "Show safe margins over the previews."),
            ("--draft", "Use selected drafts."),
            ("--output FILE", "New HTML path under the output directory."),
        ],
    )


def point(value, count):
    try:
        parts = list(map(float, value.split(",")))
        if len(parts) == count and all(0 <= x <= 1_000_000 for x in parts):
            return parts
    except ValueError:
        pass
    raise ProjectError("Invalid coordinate list.")


def adjust(row, args):
    if (args.focus is None) == (args.rect is None):
        raise ProjectError("Choose --rect or --focus.")
    if args.rect is not None:
        if any(x is not None for x in (args.at, args.zoom, args.easing)):
            raise ProjectError("Motion needs --focus.")
        row.pop("focus", None)
        row.update(rect=point(args.rect, 4), units=args.units or "normalized")
    else:
        if args.units:
            raise ProjectError("Focus uses normalized units.")
        x, y = point(args.focus, 2)
        n = "0f" if args.at is None else args.at
        if not (n.endswith("f") and len(n) <= 11 and n[:-1].isascii() and n[:-1].isdigit()):
            raise ProjectError("Use a local frame such as 24f.")
        index = int(n[:-1])
        keys = [k for k in row.get("focus", []) if k["frame"] != index] if args.at else []
        keys.append(
            dict(
                frame=index,
                x=x,
                y=y,
                zoom=1 if args.zoom is None else args.zoom,
                easing=args.easing or "linear",
            )
        )
        row["focus"] = sorted(keys, key=lambda p: p["frame"])
        row.pop("rect", None)
        row.pop("units", None)
    row["fit"] = "cover"


def override(p, v, args, op):
    if bool(args.shot) == bool(args.occurrence):
        raise ProjectError("Choose --shot or --occurrence.")
    key = args.shot or args.occurrence
    rows = v.setdefault("shots" if args.shot else "occurrences", {})
    if op == "reset" and key not in rows:
        raise ProjectError("Unknown override.")
    row = rows.setdefault(key, {})
    if op == "reset":
        if sum((args.inherit_source, args.original, args.remove)) != 1:
            raise ProjectError("Choose --inherit-source, --original or --remove.")
        if args.remove:
            del rows[key]
        else:
            row["mode"] = "original" if args.original else "inherit"
        return
    if op == "frame" and not args.alternate:
        adjust(row, args)
        row["mode"] = "original"
        return
    if "source" in row:
        row.update(choices=[row.pop("source")], selected=1, approved=1)
    history = row.setdefault("choices", [])
    index = row.get("selected", row.get("approved", 0))
    if op == "source":
        item = {
            k: getattr(args, k)
            for k in ("asset", "media", "candidate", "start", "policy", "audio")
            if getattr(args, k) is not None
        }
        if args.asset and not args.candidate:
            from .assets import Catalog

            item["candidate"] = (
                Catalog(p).get_asset(args.asset).value.get("approval", {}).get("candidate")
            )
            if not item["candidate"]:
                raise ProjectError("Choose an existing candidate.")
        history.append(item)
        row["selected"] = len(history)
    elif op == "select":
        row["selected"] = args.revision
    elif not index:
        raise ProjectError("Select an alternate first.")
    elif op == "frame":
        item = copy.deepcopy(history[index - 1])
        adjust(item.setdefault("framing", {}), args)
        history.append(item)
        row["selected"] = len(history)
    else:
        row["approved"] = index
    row["mode"] = "alternate"


def change(p, args, op):
    path = p.root / "cineyml.yml"
    previous = p.inputs["cineyml.yml"]
    doc = edit._document(previous, "cineyml.yml")
    values = doc.setdefault("variants", {})
    old = values.get(args.name)
    edit._guard_aliases(doc, values, old)
    before = p.manifest.value.get("variants", {}).get(args.name)
    if op == "add":
        if old is not None:
            raise ProjectError("Variant already exists.")
        values[args.name] = dict(canvas=dict(width=args.width, height=args.height), fit=args.fit)
        for k in ("profile", "background"):
            if getattr(args, k):
                values[args.name][k] = getattr(args, k)
        if args.default:
            doc["default_variant"] = args.name
    else:
        if old is None:
            raise ProjectError("Unknown variant.")
        values[args.name] = copy.deepcopy(before)
        override(p, values[args.name], args, op)
    changes = {path: edit._dump(doc)}
    edit._validate(p.root, changes)
    if not args.dry_run:
        edit._commit(p, changes, {path: previous.encode()})
    return emit(
        args,
        dict(
            variant=args.name,
            dry_run=args.dry_run,
            before=before,
            after=values[args.name],
            default=doc.get("default_variant"),
        ),
    )


def resolved(p, draft):
    clips, notes, _ = resolve_clips(p, "animatic" if draft else "film")
    return arrange(p, clips, notes)


def details(item):
    c = item.clip
    s = c.picture
    return dict(
        shot=c.shot.definition,
        occurrence=c.shot.id,
        first=item.first_frame,
        end=item.end_frame,
        media=s.media_id,
        asset=s.asset,
        candidate=s.candidate,
        sha256=s.sha256,
        framing=c.framing,
        crop=framing.at(c.framing, 0) if c.framing else None,
        audio="alternate" if c.alternate_audio else "shared",
    )


def compare(args, config):
    from .output.comparison import save

    names = args.variants.split(",") if args.variants else list(config)
    if (
        not args.shot
        or not 1 <= len(names) <= 8
        or len(set(names)) != len(names)
        or (args.frame is not None and args.time is not None)
    ):
        raise ProjectError("Choose a shot, one through eight formats and a single local position.")
    pairs = []
    for name in names:
        p = open_project(args.project, args.cut)
        variants.activate(p, name)
        cut = resolved(p, args.draft)
        match = next((x for x in cut.placements if x.clip.shot.id == args.shot), None)
        try:
            frame = (
                boundary(Fraction(args.time), p.fps) if args.time is not None else (args.frame or 0)
            )
        except (ValueError, ZeroDivisionError) as exc:
            raise ProjectError("Invalid local time.") from exc
        if (
            not match
            or not match.clip.framing
            or not 0 <= frame < match.end_frame - match.first_frame
        ):
            raise ProjectError("Unknown shot, unavailable picture or frame outside occurrence.")
        row = details(match)
        row.update(variant=name, crop=framing.at(match.clip.framing, frame), frame=frame)
        pairs.append((p, cut, match, row))
    return emit(args, dict(output=save(pairs, args), formats=[item[-1] for item in pairs]))


def execute(args):
    op = args.operation.split()[-1]
    p = open_project(args.project, getattr(args, "cut", None))
    p.metadata_only = p.portable
    config = p.manifest.value.get("variants", {})
    if op == "list":
        return emit(
            args, dict(default=p.manifest.value.get("default_variant"), variants=list(config))
        )
    if op == "compare":
        return compare(args, config)
    if op == "show":
        variants.activate(p, args.name)
        data = dict(
            variant=args.name,
            configuration=config[args.name],
            target=str(p.film.relative_to(p.root)),
        )
        if args.resolved:
            data.update(shots=[details(x) for x in resolved(p, args.draft).placements])
        return emit(args, data)
    with locked(p):
        return change(p, args, op)
