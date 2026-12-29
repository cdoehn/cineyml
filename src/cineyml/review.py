"""Align final output frames by exact editorial time, with explicit provenance."""

from collections import defaultdict
from fractions import Fraction

from .commands import emit, leaf
from .cut import boundary
from .editions import approved
from .framing import at
from .output.destination import verified_output
from .output.review_data import current
from .project.data import ProjectError
from .project.loader import open_project
from .timecode import code
from .variants import activate


def register(commands):
    node = leaf(
        commands,
        "review",
        "Sample verified renders by edit time. Never render or approve media.",
        "--animatic --html --layout mobile",
        execute,
        options=[
            ("--cut ID", "Choose a working cut. Default main."),
            ("--approved ID", "Choose a recorded approval instead of a working cut."),
            (
                "--cuts IDS",
                "Compare equivalent cuts at different rates. Comma-separated, in output order.",
            ),
            ("--variant ID", "Choose one named format. Default project choice."),
            ("--variants IDS", "Comma-separated formats, up to four."),
            ("--animatic", "Read full animatics instead of full films."),
            ("--sequence ID", "Limit to a sequence."),
            ("--scene ID", "Limit to a scene."),
            ("--shot ID", "Limit to a single shot occurrence."),
            ("--passage N", "One-based scene or sequence passage.", dict(type=int)),
            (
                "--range START",
                "Absolute start and exclusive end as seconds, Nf or timecodes.",
                dict(dest="interval", nargs=2),
            ),
            (
                "--samples LIST",
                "first,middle,last (default), a subset or none. Named events alone default to none.",
            ),
            ("--events LIST", "Comma-separated event, cue, cut, transition or all."),
            (
                "--event ID",
                "Sample only matching event names by default. Repeat to combine.",
                dict(action="append"),
            ),
            (
                "--offsets LIST",
                "Offsets around markers in frames. Default -1,0,1. Use --offsets=-1,0,1.",
            ),
            (
                "--limit N",
                "Maximum distinct samples, 1 to 2000. Default 600.",
                dict(type=int, default=600),
            ),
            (
                "--size PX",
                "Thumbnail long edge, 64 to 1280. Default 480.",
                dict(type=int, default=480),
            ),
            (
                "--frames-dir PATH",
                "Write selected unique JPEGs to a new directory under the output folder.",
            ),
            ("--html", "Write a new offline HTML viewer with embedded samples."),
            (
                "--output FILE",
                "New HTML path under the output directory. Default review-CUT-KIND.html.",
            ),
            (
                "--layout MODE",
                "Viewer layout, desktop (default) or mobile.",
                dict(choices=["desktop", "mobile"], default="desktop"),
            ),
            (
                "--originals",
                "Include available full sources with crop outlines in HTML. No downloads.",
            ),
            ("--guides", "Start the HTML viewer with safe margins enabled."),
        ],
    )
    for action in node._actions:
        if action.dest == "interval":
            action.metavar = ("START", "END")
    node.syntax = node.syntax.replace("--range START]", "--range START END]")


def combinations(args):
    if (
        sum(bool(v) for v in (args.cuts, args.cut, args.approved)) > 1
        or (args.approved and args.animatic)
        or (args.variants and args.variant)
    ):
        raise ProjectError(
            "Choose one cut selector and one format selector. Approved outputs are films."
        )
    cuts = args.cuts.split(",") if args.cuts else [args.cut or args.approved or "main"]
    names = args.variants.split(",") if args.variants else [args.variant]
    if len(cuts) == 1:
        cuts *= len(names)
    if len(names) == 1:
        names *= len(cuts)
    if (
        len(cuts) != len(names)
        or len(cuts) > 4
        or "" in names
        or len(set(zip(cuts, names))) != len(cuts)
    ):
        raise ProjectError("Choose up to four distinct outputs. Pair cuts and formats in order.")
    return zip(cuts, names, strict=True)


def read_output(args, cut, name, kind):
    p = (
        approved(args.project, cut, metadata_only=True)
        if args.approved
        else open_project(args.project, cut)
    )
    activate(p, name)
    proof, snap = verified_output(p, kind)
    try:
        now, current_cut = current(p, kind)
    except OSError, ProjectError:
        now, current_cut = None, None
    state = (
        "unverifiable"
        if not now or not snap
        else "current"
        if now["fingerprint"] == snap["fingerprint"]
        else "stale"
    )
    snap = snap or now
    if not snap:
        raise ProjectError("No edit index available for this output.")
    entry = dict(
        cut=p.cut_id,
        variant=p.variant,
        kind=kind,
        verified=True,
        edit=state,
        files=proof["files"],
        fingerprint=proof["edit_fingerprint"],
        fps=snap["fps"],
        frames=snap["frames"],
        safe_area=snap["safe_area"],
        shots=snap["shots"],
        markers=snap["marks"],
    )
    return p, current_cut if state == "current" else None, entry


def compatible(a, b):
    if len(a["shots"]) != len(b["shots"]):
        return False
    for x, y in zip(a["shots"], b["shots"], strict=True):
        if any(
            x[k] != y[k]
            for k in (
                "occurrence",
                "shot",
                "scene",
                "sequence",
                "transition",
                "start_time",
                "end_time",
            )
        ):
            return False

    def markers(item):
        return [
            (m["kind"], m["name"], m["occurrence"], Fraction(m["frame"]) / Fraction(item["fps"]))
            for m in item["markers"]
            if m["kind"] == "event"
        ]

    left, right = markers(a), markers(b)
    return len(left) == len(right) and all(
        x[:3] == y[:3] and abs(x[3] - y[3]) <= max(1 / Fraction(a["fps"]), 1 / Fraction(b["fps"]))
        for x, y in zip(left, right, strict=True)
    )


def bounds(args, view):
    fields = ("scene", "sequence", "shot")
    if sum(getattr(args, k) is not None for k in (*fields, "interval")) > 1 or (
        args.passage is not None and not (args.scene or args.sequence)
    ):
        raise ProjectError("Choose one selector. Passage requires a scene or sequence.")
    if args.interval:
        from .cut import Cut
        from .output.window import select

        clock = Cut([], Fraction(view["fps"]), 48000, view["frames"], 0)
        window = select(clock, dict(width=2, height=2), interval=args.interval)
        return window.first_frame, window.end_frame, view["shots"]
    for field in fields:
        key = getattr(args, field)
        if key is None:
            continue
        groups = []
        inside = False
        for shot in view["shots"]:
            if shot["occurrence" if field == "shot" else field] == key:
                if not inside:
                    groups.append([])
                groups[-1].append(shot)
                inside = True
            else:
                inside = False
        n = args.passage if args.passage is not None else 1
        if not 1 <= n <= len(groups) or len(groups) > 1 and args.passage is None:
            raise ProjectError("Missing or ambiguous selection. Choose a valid ID and passage.")
        rows = groups[n - 1]
        return rows[0]["first"], rows[-1]["end"], rows
    return 0, view["frames"], view["shots"]


def schedule(args, view):
    low, high, shots = bounds(args, view)
    modes = set((args.samples or ("none" if args.event else "first,middle,last")).split(","))
    if modes - {"first", "middle", "last", "none"} or "none" in modes and len(modes) > 1:
        raise ProjectError("Invalid sample selector.")
    kinds = set(args.events.split(",")) if args.events else set()
    if "all" in kinds:
        kinds.update(("event", "cue", "cut", "transition"))
    if kinds - {"all", "event", "cue", "cut", "transition"}:
        raise ProjectError("Unknown marker class.")
    try:
        offsets = sorted(set(map(int, (args.offsets or "-1,0,1").split(","))))
        if len(offsets) > 33 or max(map(abs, offsets)) > 100000:
            raise ValueError
    except ValueError as exc:
        raise ProjectError("Use up to 33 integer marker offsets.") from exc
    selected = defaultdict(list)
    for s in shots:
        first, last = max(low, s["first"]), min(s["end"], high) - 1
        if first > last:
            continue
        for place, frame in (("first", first), ("middle", (first + last + 1) // 2), ("last", last)):
            if place in modes:
                selected[frame].append(dict(kind=place, occurrence=s["occurrence"]))
    missing = set(args.event or [])
    omitted = 0
    for m in view["markers"]:
        named = m["name"] in (args.event or []) and m["kind"] == "event"
        if not named and m["kind"] not in kinds:
            continue
        if not low <= m["frame"] <= high:
            continue
        if args.shot and m["occurrence"] and m["occurrence"] != args.shot:
            continue
        if named:
            missing.discard(m["name"])
        for offset in offsets:
            n = m["frame"] + offset
            if low <= n < high:
                selected[n].append(dict(**m, offset=offset))
            else:
                omitted += 1
    if missing or not selected:
        raise ProjectError("No matching frames or event outside the requested selection.")
    return selected, omitted


def sample_grid(args, views):
    selected, clipped = schedule(args, views[0])
    rate = Fraction(views[0]["fps"])
    rows = []
    for frame in sorted(selected)[: args.limit]:
        time = frame / rate
        results = []
        for i, v in enumerate(views):
            fps = Fraction(v["fps"])
            n = boundary(time, fps)
            if not 0 <= n < v["frames"]:
                results.append(dict(output=i, missing=True, frame=n))
                continue
            active = [
                dict(
                    occurrence=s["occurrence"],
                    shot=s["shot"],
                    scene=s["scene"],
                    source=s["source"],
                    crop=at(s["framing"], n - s["first"]) if s["framing"] else None,
                )
                for s in v["shots"]
                if s["first"] <= n < s["end"]
            ]
            results.append(
                dict(
                    output=i,
                    frame=n,
                    delta=str(n / fps - time),
                    timecode=code(n, fps),
                    active=active,
                    artifact=f"o{i + 1}-f{n:09d}",
                )
            )
        rows.append(
            dict(
                id=f"f{frame:09d}",
                frame=frame,
                time=str(time),
                timecode=code(frame, rate),
                reasons=selected[frame],
                views=results,
            )
        )
    return dict(
        samples=rows,
        total=len(selected),
        omitted=len(selected) - len(rows),
        clipped_offsets=clipped,
        limit=args.limit,
    )


def execute(args):
    if not 1 <= args.limit <= 2000 or not 64 <= args.size <= 1280:
        raise ProjectError("Use --limit 1 through 2000 and --size 64 through 1280.")
    if (args.output or args.originals or args.guides) and not args.html:
        raise ProjectError("Use --html for viewer options.")
    kind = "animatic" if args.animatic else "film"
    inputs = []
    diagnostics = []
    for cut, name in combinations(args):
        try:
            item = read_output(args, cut, name, kind)
        except (ProjectError, OSError) as exc:
            diagnostics.append(
                dict(
                    code="OUTPUT_UNAVAILABLE",
                    cut=cut,
                    variant=name,
                    message=str(exc) if isinstance(exc, ProjectError) else "Cannot read output.",
                )
            )
            continue
        if item[2]["edit"] != "current":
            diagnostics.append(dict(code="EDIT_" + item[2]["edit"].upper(), cut=cut, variant=name))
        inputs.append(item)
    views = [v for _, _, v in inputs]
    result = dict(schema="cineyml-review-1", outputs=views, diagnostics=diagnostics, samples=[])
    if views and not all(compatible(views[0], v) for v in views[1:]):
        diagnostics.append(dict(code="EDIT_MISMATCH"))
    if (
        not views
        or any(d["code"] in ("OUTPUT_UNAVAILABLE", "EDIT_MISMATCH") for d in diagnostics)
        or len(views) > 1
        and diagnostics
    ):
        emit(args, result)
        return 1
    result.update(sample_grid(args, views))
    if result["omitted"]:
        diagnostics.append(dict(code="SAMPLE_LIMIT", count=result["omitted"]))
    if any(v.get("missing") for row in result["samples"] for v in row["views"]):
        diagnostics.append(dict(code="MISSING_COVERAGE"))
    if args.html or args.frames_dir:
        from .output.review import export

        export(args, inputs, result)
    emit(args, result)
    return int(any(d["code"] in ("MISSING_COVERAGE", "EDIT_STALE") for d in diagnostics))
