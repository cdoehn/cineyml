"""Creative editing, profile choices and explicit measurement recipes."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import edit
from .commands import emit, group, leaf
from .effects import AUDIO, PICTURE, numeric, public, stack
from .generation.ledger import locked
from .output import quality
from .project.data import Field, ProjectError
from .project.loader import open_project
from .project.paths import resolve

_SELECTION = ("scene", "passage", "track", "group", "range", "file", "media")


def _seconds(interval):
    if interval is None:
        return None
    from .output.window import _decimal

    if not isinstance(interval, list) or len(interval) != 2:
        raise ProjectError("Use two decimal seconds for the time range.")
    a, b = (_decimal(str(t), "--range") for t in interval)
    if a >= b or b - a < 1 / 1000000 or b > 10**9:
        raise ProjectError("Use a nonempty increasing range in seconds.")
    return float(a), float(b)


def config(doc):
    value = doc.value
    doc.fields(optional=("presets", "profiles", "recipes", "validation"))
    for name in value:
        if not isinstance(value[name], dict):
            doc[name].fail("Expected a mapping.")
    presets = value.get("presets", {})
    for key in presets:
        item = doc["presets"][key]
        seen = set()
        row = item.value
        while True:
            if not isinstance(row, dict):
                item.fail("Expected an effect preset mapping.")
            if "preset" not in row:
                if not isinstance(row.get("type"), str) or row["type"] not in (PICTURE | AUDIO):
                    item.fail("Unknown or missing effect type.")
                break
            ref = row["preset"]
            if not isinstance(ref, str) or ref not in presets or ref in seen:
                item.fail("Unknown or cyclic effect preset.")
            seen.add(ref)
            row = presets[ref]
    for key in value.get("profiles", {}):
        profile = doc["profiles"][key]
        profile.fields(optional=("audio", "video"))
        if "video" in profile.value:
            video = profile["video"]
            v = video.fields(
                optional=("codec", "color_space", "range", "bit_depth", "width", "height", "fps")
            )
            if (
                v.get("codec", "ffv1") not in ("h264", "libx264", "ffv1", "prores")
                or v.get("range", "limited") != "limited"
                or v.get("color_space", "bt709") not in ("bt709", "smpte170m")
                or v.get("bit_depth", 8) not in (8, 10)
            ):
                video.fail("Unsupported SDR profile.")
            for key in ("width", "height"):
                if key in v:
                    video[key].positive(integer=True)
        if "audio" in profile.value:
            audio = profile["audio"]
            a = audio.fields(
                optional=(
                    "codec",
                    "sample_rate",
                    "bit_depth",
                    "mode",
                    "target_lufs",
                    "max_true_peak_dbtp",
                    "tolerance_lu",
                    "on_conflict",
                )
            )
            if (
                a.get("mode", "off") not in ("off", "measure", "gain_only", "dynamic")
                or a.get("on_conflict", "fail") not in ("fail", "limit_gain")
                or a.get("codec", "aac") not in ("aac", "pcm_s24le")
                or a.get("bit_depth", 24) != 24
            ):
                audio.fail("Unsupported audio profile.")
            if "sample_rate" in a:
                audio["sample_rate"].positive(integer=True)
            for name, lo, hi in [
                ("target_lufs", -70, 0),
                ("max_true_peak_dbtp", -18, 0),
                ("tolerance_lu", 0, 10),
            ]:
                if name in a:
                    numeric(audio[name], lo, hi)
    if "validation" in value:
        v = doc["validation"]
        validation = v.fields(
            optional=("sets", "on_render", "on_preview", "on_delivery", "strict", "on_stems")
        )
        if "strict" in validation:
            v["strict"].boolean()
        if not isinstance(validation.get("sets", {}), dict):
            v.fail("Expected named check sets.")
        for name, ids in validation.get("sets", {}).items():
            if name == "none" or not ids:
                v.fail("Choose a nonempty named set.")
            quality.selection(validation, "run", name)
        for action in ("render", "preview", "delivery", "stems"):
            quality.selection(validation, action)
    for name in value.get("recipes", {}):
        recipe = doc["recipes"][name]
        row = recipe.fields(
            ("action",), ("shot", "profile", "bypass_effect", "checks", "only", *_SELECTION)
        )
        action = recipe["action"].text()
        if action not in ("preview", "compare", "check"):
            recipe.fail("Use a preview, compare or check recipe.")
        if action != "check" and any(k in row for k in _SELECTION):
            recipe.fail("Use selection fields in a check recipe.")
        if "range" in row:
            _seconds(row["range"])
        if "passage" in row:
            recipe["passage"].positive(integer=True)
        for field in (
            "shot",
            "profile",
            "bypass_effect",
            "checks",
            "file",
            "media",
            "scene",
            "group",
            "track",
        ):
            if field in row:
                recipe[field].text()
        if "profile" in row and row["profile"] not in value.get("profiles", {}):
            recipe.fail("Unknown mastering profile.")
        if action == "compare" and not ("shot" in row and "bypass_effect" in row):
            recipe.fail("A comparison needs a shot and bypass_effect.")
        if "bypass_effect" in row and action != "compare":
            recipe.fail("Only comparisons can bypass an effect.")
        selected = quality.selection(
            value.get("validation", {}), "run", row.get("checks"), row.get("only")
        )
        if action == "check" and not selected:
            recipe.fail("Choose a check or set to run.")


def plan(project, action, args=None):
    data = project.manifest.value.get("mastering", {})
    name = getattr(args, "profile", None)
    if name and name not in data.get("profiles", {}):
        raise ProjectError(f"Unknown mastering profile {name}.")
    selected = data.get("profiles", {}).get(name, {})
    cfg = data.get("validation", {})
    ids = quality.selection(
        cfg,
        action,
        getattr(args, "checks", None),
        getattr(args, "only", None),
        getattr(args, "all", False),
    )
    strict = getattr(args, "strict", None)
    return ids, cfg.get("strict", False) if strict is None else strict, selected.get("audio", {})


def normalize(project, cut, audio, *, analyze=False):
    from .output.audio import audio as audio_graph
    from .output.ffmpeg import Graph
    from .output.window import select

    settings = project.manifest.value["render"]
    mode = audio.get("mode", "off")
    if mode == "off" and not analyze:
        return {}
    graph = Graph(cut, settings, select(cut, settings))
    audio_graph(graph)
    with TemporaryDirectory() as work:
        path = Path(work) / "mix.wav"
        graph.run_graph(Path(work), ["-map", "[audio]", "-c:a", "pcm_f32le", str(path)])
        results = quality.measure(path)
    measured = results["integrated_loudness"]
    peak = results["true_peak"]
    results.update(mode=mode, gain_db=0, status="measured")
    if measured is None or peak is None:
        results.update(status="silence_or_too_short")
        return results
    if mode not in ("gain_only", "dynamic"):
        return results
    gain = audio.get("target_lufs", -18) - measured
    ceiling = audio.get("max_true_peak_dbtp", -1)
    if gain + peak > ceiling and mode == "gain_only":
        if audio.get("on_conflict", "fail") == "fail" and gain + peak - ceiling > audio.get(
            "tolerance_lu", 0.5
        ):
            raise ProjectError(
                "Loudness target conflicts with true-peak ceiling. Lower the target or enable dynamics explicitly."
            )
        gain = ceiling - peak
        results["status"] = "limited_gain"
    results["gain_db"] = gain
    if not analyze:
        effects = cut.layout.master.setdefault("effects", [])
        effects.append(dict(id="profile-gain", type="gain", gain_db=gain, enabled=True))
        if mode == "dynamic":
            effects.append(
                dict(
                    id="profile-limit",
                    type="limiter",
                    ceiling_dbtp=ceiling,
                    lookahead_ms=5,
                    release_ms=100,
                    enabled=True,
                )
            )
    return results


def register(commands):
    fx = group(commands, "effects", "Inspect or edit ordered picture and sound processing.")
    master = group(
        commands,
        "mastering",
        "Choose delivery profiles and run optional measurement or preview recipes.",
    )
    profiles = group(master, "profile", "Manage reusable mastering profiles.")
    checks = group(
        commands, "check", "Run selected quality checks only. Normal production skips these checks."
    )
    name = ("id", "ID", "Stable identifier in the selected scope.")
    cut = ("--cut ID", "Choose a working cut. Default main.")
    shot = ("--shot ID", "Select a shot in the working cut.")
    delivery = ("--delivery DIRECTORY", "Use a delivery folder relative to the project.")
    profile = ("--profile NAME", "Choose a mastering profile from cineyml.yml.")
    dry = ("--dry-run", "Preview without publishing changes.")
    file = (
        "--file PATH",
        "Read a YAML fragment from this project, or - for stdin.",
        dict(required=True),
    )
    scope = [
        cut,
        shot,
        ("--scene ID", "Select a scene look."),
        ("--sequence ID", "Select a sequence look."),
        ("--track ID", "Select a sound track."),
        ("--group NAME", "Select a sound group."),
        ("--overlay ID", "Select a video overlay."),
        ("--master-bus", "Process the complete audio sum."),
    ]
    leaf(
        fx,
        "list",
        "List types or display the selected effect chain.",
        "--json",
        execute,
        [],
        [*scope, ("--resolved", "Resolve presets, validated defaults and order.")],
    )
    leaf(
        fx,
        "describe",
        "Show defaults, ranges and extra input fields.",
        "bloom --json",
        execute,
        [name],
    )
    for action, summary, sample, options in [
        ("set", "Create or patch this effect.", "lights --file -", [file]),
        (
            "move",
            "Reorder in one chain.",
            "lights --before background",
            [
                ("--before ID", "Move before this effect."),
                ("--after ID", "Move after this effect."),
            ],
        ),
        (
            "duplicate",
            "Copy a step with a new ID.",
            "lights --as copy",
            [("--as ID", "ID of the new effect.", dict(dest="new", required=True))],
        ),
        ("bypass", "Disable a step without discarding parameters.", "lights", []),
        ("enable", "Re-enable a bypassed step.", "lights", []),
        ("remove", "Remove one effect from the chain.", "lights", []),
    ]:
        leaf(
            fx,
            action,
            summary,
            sample + " --shot pass --dry-run",
            execute,
            [name],
            [*scope, *options, dry],
        )
    leaf(
        profiles,
        "set",
        "Create or replace a named mastering profile.",
        "review --file - --dry-run",
        execute,
        [name],
        [cut, file, dry],
    )
    leaf(
        profiles,
        "remove",
        "Remove a named mastering profile.",
        "review --dry-run",
        execute,
        [name],
        [cut, dry],
    )
    leaf(profiles, "list", "List named profiles in this project.", "--json", execute, [], [cut])
    leaf(master, "doctor", "Report local FFmpeg processing capabilities.", "--json", execute)
    leaf(
        master,
        "analyze",
        "Measure the full program before profile gain.",
        "--cut main",
        execute,
        [],
        [cut, profile],
    )
    leaf(
        master,
        "preview",
        "Encode a separate quick preview for a profile.",
        "--shot pass --dry-run",
        execute,
        [],
        [cut, shot, profile, dry],
    )
    leaf(
        master,
        "run",
        "Run a named preview, comparison or quality recipe.",
        "compare --json",
        execute,
        [name],
        [cut, delivery, dry],
    )
    leaf(checks, "list", "List check IDs, scopes and costs.", "--json", execute)
    leaf(
        checks,
        "describe",
        "Explain the input and cost of a check.",
        "audio.true_peak",
        execute,
        [name],
    )
    node = leaf(
        checks,
        "run",
        "Measure an existing output or source without rendering.",
        "--delivery output/delivery-id --only audio.true_peak",
        execute,
        [],
        [
            cut,
            shot,
            profile,
            delivery,
            ("--file PATH", "Existing output file relative to the project."),
            ("--media ID", "Measure one managed original."),
            (
                "--range START END",
                "Measure only this half-open interval in seconds. Whole-file checks do not apply.",
                dict(nargs=2),
            ),
            ("--scene ID", "Measure a scene in an existing delivery, using its saved edit."),
            (
                "--passage N",
                "Select a repeated scene in playback order, starting at 1.",
                dict(type=int),
            ),
            ("--track ID", "Check a delivered sound track instead of the master."),
            ("--group ID", "Check a delivered sound group instead of the master."),
            ("--refresh", "Recompute selected decode measurements without using cached results."),
            dry,
        ],
    )
    flags(node)


def flags(parser, profile=False):
    if profile:
        parser.syntax += " [--profile NAME]"
        parser.options.add_argument(
            "--profile",
            metavar="NAME",
            help="Choose a mastering profile. Normalization is off by default.",
        )
    parser.syntax += " [--checks SET | --only ID | --all] [--strict | --advisory]"
    parser.options.add_argument(
        "--checks",
        metavar="SET",
        help="Choose a named check set. Use none to suppress configured checks.",
    )
    parser.options.add_argument(
        "--only",
        metavar="ID",
        action="append",
        help="Run just this quality check. Repeat for more.",
    )
    parser.options.add_argument("--all", action="store_true", help="Run all quality checks.")
    group = parser.options.add_mutually_exclusive_group()
    group.add_argument(
        "--strict",
        action="store_true",
        default=None,
        help="Return an error on failed or unavailable checks.",
    )
    group.add_argument(
        "--advisory",
        dest="strict",
        action="store_false",
        help="Report findings without failing the operation.",
    )


def change(project, args):
    action = args.operation.split()[-1]
    audio = False
    if args.operation.startswith("mastering"):
        path = project.root / "cineyml.yml"
    else:
        owners = [
            k
            for k in ("shot", "scene", "sequence", "track", "group", "overlay", "master_bus")
            if getattr(args, k)
        ]
        if len(owners) > 1:
            raise ProjectError("Choose only one effect scope.")
        path = resolve(project.root, project.file("timeline"))
        if args.shot:
            from .timeline import _expand

            found = [s for s in _expand(project) if s.id == args.shot or s.definition == args.shot]
            if not found:
                raise ProjectError("Unknown shot.")
            shot = found[0]
            args.shot = shot.definition
            path = project.root / shot.source.file
            if shot.includes and "occurrence" in shot.source.value:
                path = resolve(project.root, shot.includes[-1])
    old = path.read_bytes()
    doc = edit._document(old.decode(), path.name)
    args.field = None
    if args.operation.startswith("mastering"):
        cfg = doc.setdefault("mastering", {}).setdefault("profiles", {})
        if action == "list":
            return emit(args, cfg)
        if action == "set":
            cfg[args.id] = edit._patch(project, args)
        elif args.id in cfg:
            del cfg[args.id]
        else:
            raise ProjectError("Unknown profile.")
        payload = cfg
    else:

        def find(rows, name):
            matches = [r for r in rows if r.get("id") == name]
            if len(matches) != 1:
                raise ProjectError("Missing or ambiguous target.")
            return matches[0]

        if args.shot:
            owner = find(doc["timeline"], args.shot)
        elif args.master_bus or args.track or args.group or args.overlay:
            tracks = doc.setdefault("tracks", {})
            audio = not args.overlay
            if args.master_bus:
                owner = tracks.setdefault("master", {})
            elif args.group:
                owner = tracks.setdefault("groups", {}).setdefault(args.group, {})
            else:
                owner = find(
                    tracks.get("video" if args.overlay else "audio", []), args.overlay or args.track
                )
        else:
            owner = doc.setdefault("finish", {})
        if args.scene or args.sequence:
            rows = owner.setdefault(
                "scene_effects" if args.scene else "sequence_effects", {}
            ).setdefault(args.scene or args.sequence, [])
        else:
            rows = owner.setdefault("effects", [])
        if action == "list":
            if args.resolved:
                return emit(
                    args,
                    public(
                        stack(
                            project, edit.load_yaml(None, path.name, text=edit._dump(rows)), audio
                        )
                    ),
                )
            if not owners:
                return emit(args, dict(picture=sorted(PICTURE), audio=sorted(AUDIO), effects=rows))
            return emit(args, rows)
        edit._guard_aliases(doc, owner, rows)
        if action == "set":
            patch = edit._patch(project, args)
            if "id" in patch and patch["id"] != args.id:
                raise ProjectError("Effect IDs must match.")
            if not any(r.get("id") == args.id for r in rows):
                rows.append(dict(id=args.id))
            find(rows, args.id).update(patch)
        else:
            row = find(rows, args.id)
            if action == "move":
                if bool(args.before) == bool(args.after):
                    raise ProjectError("Use --before or --after.")
                rows.remove(row)
                rows.insert(
                    rows.index(find(rows, args.before or args.after)) + int(bool(args.after)), row
                )
            elif action == "remove":
                rows.remove(row)
            elif action == "duplicate":
                from copy import deepcopy

                rows.append(dict(deepcopy(row), id=args.new))
            else:
                row["enabled"] = action == "enable"
        payload = rows
    changes = {path: edit._dump(doc)}
    edit._validate(project.root, changes)
    if not args.dry_run:
        edit._commit(project, changes, {path: old})
    return emit(args, dict(dry_run=args.dry_run, updated=payload))


def execute(args):
    op = args.operation
    if op == "check list":
        return emit(args, [quality.describe(k) for k in quality.CHECKS])
    if op == "check describe":
        return emit(args, quality.describe(args.id))
    if op == "effects describe":
        from .effects import SPECIAL

        options = {**PICTURE, **AUDIO}
        if args.id not in options:
            raise ProjectError("Unknown effect.")
        return emit(
            args,
            dict(
                type=args.id,
                scope="picture" if args.id in PICTURE else "audio",
                parameters={
                    k: dict(default=v[0], minimum=v[1], maximum=v[2])
                    for k, v in options[args.id].items()
                },
                fields=SPECIAL.get(args.id, []),
            ),
        )
    if op == "mastering doctor":
        from .output.ffmpeg import _command

        info = {}
        for key, items in [
            ("filters", "gblur blend lut3d maskedmerge afir ebur128 loudnorm alimiter"),
            ("encoders", "libx264 aac ffv1 prores_ks"),
        ]:
            available = {
                r[1]
                for line in _command(["ffmpeg", "-hide_banner", "-" + key]).decode().splitlines()
                if len(r := line.split()) > 1
            }
            info[key] = {name: name in available for name in items.split()}
        return emit(args, info)
    project = open_project(args.project, args.cut)
    if op.startswith(("effects ", "mastering profile ")):
        with locked(project):
            return change(project, args)
    from .cut import arrange
    from .output.render import render
    from .sources import resolve_clips

    recipe = {}
    if op == "mastering run":
        recipe = project.manifest.value.get("mastering", {}).get("recipes", {}).get(args.id, {})
        if recipe.get("action") not in ("compare", "preview", "check"):
            raise ProjectError("Unknown recipe or action.")
        args.profile = recipe.get("profile")
        args.shot = recipe.get("shot")
        args.checks = recipe.get("checks")
        args.only = recipe.get("only")
        for field in _SELECTION:
            setattr(args, field, recipe.get(field))
        op = "check run" if recipe["action"] == "check" else "mastering preview"
    if op == "mastering preview":
        versions = []
        for bypass in (
            [None, recipe["bypass_effect"]]
            if recipe.get("action") == "compare" and "bypass_effect" in recipe
            else [None]
        ):
            details = {}
            render(
                args.project,
                cut_id=args.cut,
                preview=True,
                shot=args.shot,
                dry_run=args.dry_run,
                details=details,
                controls=args,
                bypass=bypass,
            )
            versions.append(details)
        return emit(args, dict(previews=versions))
    if op == "mastering analyze":
        clips, notes, _ = resolve_clips(project, "film")
        cut = arrange(project, clips, notes)
        return emit(args, normalize(project, cut, plan(project, "run", args)[2], analyze=True))
    ids, strict, targets = plan(project, "run", args)
    if not ids:
        raise ProjectError("Specify --only ID, --checks SET or --all.")
    expected = {}
    scope = {
        k: getattr(args, k)
        for k in ("delivery", "shot", *_SELECTION)
        if getattr(args, k, None) is not None
    }
    if sum(k in scope for k in ("delivery", "file", "shot", "media")) > 1:
        raise ProjectError("Choose one check input.")
    if any(k in scope for k in ("track", "group", "scene")) and not args.delivery:
        raise ProjectError("--track, --group and --scene require --delivery.")
    if args.passage is not None and (not args.scene or args.passage < 1):
        raise ProjectError("--passage requires a scene and a positive number.")
    if args.track and args.group or args.scene and args.range is not None:
        raise ProjectError("Choose one stem and one time selector.")
    if any(isinstance(v, str) and not v.strip() for v in scope.values()):
        raise ProjectError("Empty check selector.")
    bounds = _seconds(args.range)
    if args.dry_run:
        if bounds:
            scope["range"] = bounds
        return emit(
            args, dict(dry_run=True, scope=scope, checks=[quality.describe(k) for k in ids])
        )
    if args.delivery:
        path, expected = quality.delivery(
            project.root, args.delivery, track=args.track, group=args.group
        )
        if args.scene:
            bounds = quality.passage(
                resolve(project.root, Field(args.delivery, "Delivery")), args.scene, args.passage
            )
    elif getattr(args, "file", None):
        path = resolve(project.root, Field(args.file, "Quality check"))
    elif getattr(args, "media", None):
        path = project.media_path(Field(args.media, "Quality check"))
    elif args.shot:
        from .assets import Catalog
        from .sources import Resolver
        from .timeline import _expand

        matches = [s for s in _expand(project) if s.id == args.shot]
        if len(matches) != 1:
            raise ProjectError("Choose a single shot occurrence.")
        path = (
            Resolver(Catalog(project), "film")
            .resolve(matches[0].source["source"], picture=True)
            .path
        )
    else:
        path = project.film
    if not path or not path.is_file():
        raise ProjectError("No matching file to check.")
    if bounds is not None:
        rows = quality.run(path, ids, expected=expected, targets=targets, bounds=bounds)
        scope["range"] = bounds
    else:
        rows = quality.recheck(
            project, path, ids, expected, targets, getattr(args, "refresh", False)
        )
    emit(args, dict(checks=rows, strict=strict, scope=scope))
    return int(strict and quality.failed(rows))
