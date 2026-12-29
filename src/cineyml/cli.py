"""Konsolenbefehl für CineYML."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

from . import editions
from .assets import Catalog
from .cut import arrange
from .diagnostics import environment_report
from .generation.adapters import protected
from .generation.cli import production_commands
from .generation.ledger import Ledger, locked
from .generation.model import Production
from .output import HTML_SUFFIXES
from .output import board as board_data
from .output.analysis import analyze
from .output.render import render
from .project.create import create
from .project.data import ProjectError
from .project.loader import open_project
from .runtime import inspect_environment
from .screenplay import describe_character, describe_scene, read_screenplay, scene_title
from .sound import mix
from .sources import resolve_clips
from .timeline import load_shots


class Parser(argparse.ArgumentParser):
    def __init__(self, *, syntax: str, **kwargs):
        super().__init__(
            usage=argparse.SUPPRESS,
            add_help=False,
            allow_abbrev=False,
            **kwargs,
        )
        self.syntax = syntax
        self.formatter_class = argparse.RawDescriptionHelpFormatter
        self.options = self.add_argument_group("Options")
        self.options.add_argument("-h", "--help", action="help", help="Show this help and exit.")

    def format_help(self):
        from .help import page

        return page(self)

    def print_help(self, file=None):
        from .help import page

        stream = sys.stdout if file is None else file
        stream.write(page(self, stream=stream))

    def error(self, message):
        # argparse enthält in Fehlertexten möglicherweise vertrauliche Eingaben.
        self.exit(
            2,
            f"Error – Missing or invalid command or argument. See {self.prog} --help.\n",
        )


def doctor(args: argparse.Namespace) -> int:
    environment = inspect_environment()
    print(environment_report(environment, as_json=args.json))
    return 0 if environment.ok else 1


def initialize(args):
    root = create(args.directory)
    print(f"Created film project “{root.name}”. Run cineyml validate to check it.")
    return 0


def _count(number: int, singular: str, plural: str) -> str:
    return f"{number} {singular if number == 1 else plural}"


def validate(args):
    project = open_project(args.project, args.cut)
    shots, notes, scenes = resolve_clips(project, "validate", full=args.full)
    cut = arrange(project, shots, notes)
    mix(cut)
    if project.review:
        editions.review(project, cut)
    Production(project).validate()
    from .variants import check_all

    check_all(project, full=args.full)
    if (
        "generation" in project.manifest.value["files"]
        or "runs_dir" in project.manifest.value["files"]
    ):
        Ledger(project).all()
    project.check_git()
    if args.json:
        print(
            json.dumps(dict(valid=True, scenes=scenes, shots=len(shots), notes=notes), default=str)
        )
        return 0
    for note in notes:
        print(note)
    if not shots:
        print("Note – The timeline is empty. Add at least one shot before rendering.")
    title = project.manifest.value["project"]["title"]
    scene_count = _count(scenes, "scene", "scenes")
    shot_count = _count(len(shots), "shot", "shots")
    print(f"Validated – {title} · {scene_count} · {shot_count}")
    return 0


def audio_report(args):
    for line in analyze(open_project(args.project), args.folder):
        print(line)
    return 0


def export_film(args):
    if not args.all_variants:
        return export_one(args)
    project = (
        editions.approved(args.project, args.approved, metadata_only=True)
        if args.approved
        else open_project(args.project, args.cut)
    )
    names = project.manifest.value.get("variants", {})
    if not names:
        raise ProjectError("Define at least one output variant.")
    results = []
    for name in names:
        args.variant = name
        try:
            results.append(export_one(args, batch=True))
        except (ProjectError, OSError) as exc:
            results.append(
                dict(variant=name, ok=False, code="VARIANT_RENDER", error=protected(str(exc)))
            )
    print(json.dumps(dict(outputs=results), indent=None if args.json else 2, default=str))
    return int(any(not row["ok"] for row in results))


def export_one(args, batch=False):
    details = {}
    override = {
        k: getattr(args, k)
        for k in (
            "crf",
            "video_bitrate",
            "audio_bitrate",
            "maxrate",
            "bufsize",
            "preset",
            "video_codec",
            "audio_codec",
        )
        if getattr(args, k) is not None
    }
    if args.no_vbv:
        override["no_vbv"] = True
    target, cut, notes = render(
        preview=args.preview,
        variant=args.variant,
        controls=args,
        encode_profile=args.encode_profile,
        overrides=override,
        dry_run=args.dry_run,
        details=details,
        directory=args.project,
        animatic=args.animatic,
        cut_id=args.cut,
        approval=args.approved,
        solo=args.solo,
        mute=args.mute,
        subtitles=args.subtitles,
        cache=args.cache,
        jobs=args.jobs,
        chunk_frames=args.chunk_frames,
        verify_cache=args.verify_cache,
        shot=args.shot,
        scene=args.scene,
        sequence=args.sequence,
        interval=args.interval,
        passage=args.passage,
        scale=args.scale,
    )
    if batch:
        return dict(**details, ok=True, notes=notes)
    for note in notes:
        print(f"Warning – {note}", file=sys.stderr)
    if args.json:
        print(json.dumps(details, default=str))
        return 0
    if args.dry_run:
        print(json.dumps(details, indent=2, default=str))
        return 0
    if details.get("checks"):
        print(json.dumps(details["checks"], indent=2))
    frames = _count(cut.frames, "frame", "frames")
    print(f"Film rendered · {target} · {frames} · {float(cut.duration):g} s")
    return 0


def storyboard(args):
    if args.layout is not None and not args.html:
        raise ProjectError("Use storyboard --html with --layout.")
    project = open_project(args.project, args.cut)
    clips, notes, _ = resolve_clips(project, "storyboard")
    if all(c.duration is not None for c in clips):
        cut = arrange(project, clips, notes)
        for note in notes:
            print(note, file=sys.stderr)
    rows = board_data.rows(clips, args.shot)
    if project.portable:
        from .generation.references import owners, story

        table = owners(project)
        by_id = {c.shot.id: c.shot.source for c in clips}
        for row in rows:
            shot = by_id[row["id"]]
            row["references"] = shot.value.get("references", [])
            row["resolved_references"] = story(
                project.resolver.catalog, "shot", shot, ancestors=True, table=table
            )
    if all(c.duration is not None for c in clips):
        indexes = {p["id"]: p for p in editions.positions(cut)}
        for row in rows:
            row.update(indexes[row["id"]])
    if args.html:
        target = board_data.write_board(project, clips, rows, args.layout or "auto")
        print(f"Storyboard created · {target}")
        return 0
    if args.json:
        print(json.dumps({"shots": rows}, ensure_ascii=False))
        return 0
    for row in rows:
        print(
            f"{row['scene']} · {row['id']} · {board_data.length(row)} · {board_data.caption(row)}"
        )
        for line in board_data.details(row):
            print("  " + line)
    if not rows:
        print("The timeline is empty.")
    return 0


def manage_assets(args):
    project = open_project(args.project)
    if args.action in ("import", "select", "approve"):
        with locked(project):
            return _manage_assets(project, args)
    return _manage_assets(project, args)


def _manage_assets(project, args):
    catalog = Catalog(project)
    if args.action == "import":
        catalog.get_asset(args.id)
        load_shots(project, read_screenplay(project), catalog)
        candidate = catalog.add(args.id, Path(args.file))
        print(f"Imported · {args.id} · {candidate}")
    elif args.action in {"select", "approve"}:
        candidate = catalog.decide(args.id, getattr(args, "candidate", None))
        print(f"{'Selected' if args.action == 'select' else 'Approved'} · {args.id} · {candidate}")
    else:
        rows = (
            [catalog.get_asset(args.id)] if args.action == "show" else list(catalog.assets.values())
        )
        if args.json:
            print(json.dumps({"assets": [row.value for row in rows]}, ensure_ascii=False))
            return 0
        if not rows:
            print("No assets declared yet.")
        for row in rows:
            data = row.value
            print(f"{data['id']} · {data['kind']} · {data['description']}")
            print(f"  Candidates · {len(data['candidates'])}")
            if args.action == "show":
                for item in data["candidates"]:
                    print(
                        f"    {item['id']} · {item.get('media', item.get('path'))} · {item['mime_type']} · {item['size_bytes']} bytes"
                    )
            for key, caption, when in (
                ("selection", "Selection", "selected_at"),
                ("approval", "Approval", "approved_at"),
            ):
                decision = data.get(key)
                value = (
                    f"{decision['candidate']} · {decision['actor']} · {decision[when]}"
                    if decision
                    else "pending"
                )
                print(f"  {caption} · {value}")
    return 0


def asset_commands(commands):
    group = commands.add_parser(
        "asset",
        prog="cineyml asset",
        syntax="COMMAND",
        description="Manage media candidates, selections and approvals.",
        help="Import, select and approve media.",
    )
    group.set_defaults(handler=manage_assets)
    actions = group.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    for action, syntax, description in (
        ("list", "[--json]", "List assets and their decision states."),
        (
            "show",
            "ASSET-ID [--json]",
            "Show all candidates, the current selection and the approved file.",
        ),
        (
            "import",
            "ASSET-ID FILE",
            "Import a local file into SSH storage as a candidate. Keep approvals unchanged.",
        ),
        (
            "select",
            "ASSET-ID CANDIDATE-ID",
            "Select a candidate while keeping the current approval.",
        ),
        ("approve", "ASSET-ID", "Verify the selected file and approve it for the film."),
    ):
        command = actions.add_parser(
            action,
            prog=f"cineyml asset {action}",
            syntax=syntax,
            description=description,
            help=description,
        )
        if action != "list":
            command.add_argument("id", help=argparse.SUPPRESS)
        if action in ("list", "show"):
            command.options.add_argument(
                "--json", action="store_true", help="Print asset details as JSON."
            )
        elif action in ("import", "select"):
            command.add_argument(
                "file" if action == "import" else "candidate", help=argparse.SUPPRESS
            )


def screenplay(args):
    script = read_screenplay(open_project(args.project))
    if args.action == "show":
        print(describe_scene(script, args.id))
    elif args.action == "character":
        print(describe_character(script, args.id))
    else:
        rows = [
            {"id": key, "number": scene.value.get("number", i), "title": scene_title(scene)}
            for i, (key, scene) in enumerate(script.scenes.items(), 1)
        ]
        if args.json:
            print(json.dumps({"scenes": rows}, ensure_ascii=False))
        else:
            for scene in rows:
                print(f"{scene['number']} · {scene['id']} · {scene['title']}")
            if not rows:
                print("No scenes in the screenplay yet.")
    return 0


def build_parser():
    parser = Parser(
        prog="cineyml",
        color=False,
        syntax="[--project DIRECTORY] COMMAND",
        description="Write a film in YAML, preview scenes and render the cut locally with FFmpeg.",
    )
    parser.options.add_argument(
        "--version",
        action="version",
        version=f"cineyml {version('cineyml')}",
        help="Show the installed CineYML version and exit.",
    )
    parser.options.add_argument(
        "--project",
        dest="locations",
        action="append",
        default=[],
        metavar="DIRECTORY",
        help="Choose a project directory before the command. By default, search the current directory and its parents.",
    )
    commands = parser.add_subparsers(
        title="Commands", metavar="COMMAND", required=True, dest="command"
    )
    from . import edit, inspection, subject_cli
    from .storage import cli as storage_cli

    subject_cli.register(commands)
    storage_cli.register(commands)
    from .storage import package

    package.register(commands)
    from . import encoding, mastering

    mastering.register(commands)

    from .output import concept

    concept.register(commands)
    encoding.register(commands)
    edit.register(commands)
    inspection.register(commands)
    from .generation import kling_cli

    kling_cli.register(commands)
    asset_commands(commands)
    delivery_commands(commands)
    production_commands(commands)
    editions_group = commands.add_parser(
        "cut",
        prog="cineyml cut",
        syntax="COMMAND",
        help="Manage alternate cuts and approvals.",
        description="Manage alternate cuts and approvals.",
    )
    operations = editions_group.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    for action, syntax, description in (
        ("list", "[--json]", "List cuts and show which ones have been approved."),
        (
            "status",
            "CUT-ID [--json]",
            "Show production status, frame ranges, missing media and review comments.",
        ),
        (
            "approve",
            "CUT-ID",
            "Save the cut and its media references once under approvals/. Use a new cut ID for revisions.",
        ),
    ):
        command = operations.add_parser(
            action,
            prog="cineyml cut " + action,
            syntax=syntax,
            description=description,
            help=description,
        )
        command.set_defaults(handler=editions.execute)
        if action != "list":
            command.add_argument("id", help=argparse.SUPPRESS)
        if action != "approve":
            command.options.add_argument(
                "--json", action="store_true", help="Print the result as JSON."
            )
    sound = commands.add_parser(
        "audio",
        prog="cineyml audio",
        syntax="COMMAND",
        description="Analyze recordings or export synchronized mixes and tracks.",
        help="Analyze and export audio.",
    )
    actions = sound.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    analysis = actions.add_parser(
        "analyze",
        prog="cineyml audio analyze",
        syntax="DIRECTORY",
        description="Report duration, integrated loudness in LUFS and sample peak in dBFS for each WAV file in the specified directory.",
        help="Analyze WAV files in a project directory.",
    )
    analysis.add_argument("folder", help=argparse.SUPPRESS)
    analysis.set_defaults(handler=audio_report)
    from .output.stems import export

    stems = actions.add_parser(
        "export",
        prog="cineyml audio export",
        syntax="[--cut CUT-ID | --approved CUT-ID]",
        description="Write synchronized WAV files and a mix report to a new directory. Include the full mix, music and effects without dialogue, groups and individual tracks.",
        help="Export the stereo mix, groups and individual tracks as WAV files.",
    )
    source = stems.options.add_mutually_exclusive_group()
    source.add_argument("--approved", metavar="CUT-ID", help="Use an approved cut.")
    stems.set_defaults(handler=export)
    movie = commands.add_parser(
        "render",
        prog="cineyml render",
        syntax="[--cut CUT-ID | --approved CUT-ID] [--animatic] [--shot ID | --scene ID | --sequence ID | --range START END] [--passage N] [--scale FACTOR] [--solo NAME] [--mute NAME] [--subtitles LANGUAGE] [--cache] [--chunk-frames N] [--jobs N] [--verify-cache]",
        description="Render an MP4 with H.264 video and AAC audio. The final film uses approved takes.",
        help="Render a local MP4 file.",
    )
    movie.options.add_argument(
        "--animatic",
        action="store_true",
        help="Create a separate preview using draft images and temporary audio.",
    )
    movie.syntax += " [--variant ID | --all-variants]"
    variants = movie.options.add_mutually_exclusive_group()
    variants.add_argument(
        "--variant", metavar="ID", help="Choose a named canvas and framing. Default project choice."
    )
    variants.add_argument(
        "--all-variants",
        action="store_true",
        help="Render all declared formats separately. Report partial failures and exit nonzero.",
    )
    area = movie.options.add_mutually_exclusive_group()
    movie.options.add_argument(
        "--cache",
        action="store_true",
        help="Cache sections in the output directory and reuse valid sections when rendering again or resuming.",
    )
    movie.options.add_argument(
        "--chunk-frames",
        type=int,
        metavar="N",
        help="Set the number of frames per cached section. Enables caching. Default 250.",
    )
    movie.options.add_argument(
        "--jobs",
        type=int,
        metavar="N",
        help="Render 1 to 32 sections in parallel. Enables caching. Default 1.",
    )
    movie.options.add_argument(
        "--verify-cache",
        action="store_true",
        help="Compare cached pixels and audio samples with a fresh sequential render before encoding. Requires extra disk space.",
    )
    movie.options.add_argument(
        "--subtitles",
        metavar="LANGUAGE",
        help="Burn captions into the picture using the project font. Omit this option for a clean picture.",
    )
    from .output import subtitles

    subs = commands.add_parser(
        "subtitles",
        prog="cineyml subtitles",
        syntax="COMMAND",
        help="Export subtitles.",
        description="Export subtitles separately from the picture.",
    )
    subcommand = subs.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    text = subcommand.add_parser(
        "export",
        prog="cineyml subtitles export",
        syntax="LANGUAGE [--cut CUT-ID | --approved CUT-ID]",
        help="Create an SRT file for one language.",
        description="Save timed captions for one language as a new UTF-8 SRT file in the output directory.",
    )
    text.add_argument("language", help=argparse.SUPPRESS)
    ref = text.options.add_mutually_exclusive_group()
    ref.add_argument("--cut", metavar="CUT-ID", help="Choose a working cut. Defaults to main.")
    ref.add_argument("--approved", metavar="CUT-ID", help="Use an approved cut.")
    text.set_defaults(handler=subtitles.export)
    area.add_argument(
        "--shot",
        metavar="ID",
        help="Render one shot including overlapping images and audio.",
    )
    area.add_argument("--scene", metavar="ID", help="Render a continuous passage of a scene.")
    area.add_argument("--sequence", metavar="ID", help="Render a continuous passage of a sequence.")
    area.add_argument(
        "--range",
        nargs=2,
        metavar=("START", "END"),
        dest="interval",
        help="Specify times in the full cut as seconds, frame numbers such as 50f or timecode HH:MM:SS:FF. The end is exclusive.",
    )
    movie.options.add_argument(
        "--passage",
        metavar="N",
        help="Select a scene or sequence passage, counting from 1. Required for repeated passages.",
    )
    movie.options.add_argument(
        "--scale",
        metavar="FACTOR",
        help="Scale a separate preview by a factor above 0 and up to 1. Both dimensions must be whole pixels. Use 0.5 to halve each dimension.",
    )
    encoding.flags(movie)
    mastering.flags(movie, profile=True)
    mastering.flags(stems, profile=True)
    movie.set_defaults(handler=export_film)
    board = commands.add_parser(
        "storyboard",
        prog="cineyml storyboard",
        syntax="[--cut CUT-ID] [--shot ID] [--json | --html [--layout MODE]]",
        description="Show shots in edit order with image status and duration.",
        help="View the storyboard in edit order.",
    )
    board.options.add_argument(
        "--shot",
        metavar="ID",
        help="Show only this shot, its direction and the surrounding continuity states.",
    )
    style = board.options.add_mutually_exclusive_group()
    style.add_argument(
        "--html",
        action="store_true",
        help="Write a self-contained HTML storyboard with thumbnails to the output directory.",
    )
    style.add_argument("--json", action="store_true", help="Print the shots as JSON.")
    board.options.add_argument(
        "--layout",
        choices=tuple(HTML_SUFFIXES),
        metavar="MODE",
        help="With --html, choose auto (default, responsive), desktop (wide shot index) "
        "or mobile (one column with touch navigation). Each layout has its own output file.",
    )
    board.set_defaults(handler=storyboard)
    check = commands.add_parser(
        "doctor",
        prog="cineyml doctor",
        syntax="[--json]",
        description="Check Python, ffmpeg and ffprobe without opening a film project.",
        help="Check media tool availability and versions.",
    )
    check.options.add_argument(
        "--json",
        action="store_true",
        help="Print a JSON report with English keys.",
    )
    check.set_defaults(handler=doctor)
    init = commands.add_parser(
        "init",
        prog="cineyml init",
        syntax="DIRECTORY",
        description="Create a film project with its own Git repository in a new or empty directory.",
        help="Create an empty film project.",
    )
    init.add_argument("directory", help=argparse.SUPPRESS)
    init.set_defaults(handler=initialize)
    inspect = commands.add_parser(
        "validate",
        prog="cineyml validate",
        syntax="[DIRECTORY] [--cut CUT-ID] [--full]",
        description="Check project files, edit references and Git exclusions. The directory is optional.",
        help="Validate the film project.",
    )
    inspect.add_argument("directory", nargs="?", help=argparse.SUPPRESS)
    inspect.options.add_argument(
        "--full",
        action="store_true",
        help="Check the size and SHA-256 digest of every registered candidate.",
    )
    inspect.set_defaults(handler=validate)
    edition = movie.options.add_mutually_exclusive_group()
    movie.options.add_argument(
        "--solo",
        metavar="NAME",
        action="append",
        default=[],
        help="With --animatic, listen only to this track or group. Repeat to combine selections.",
    )
    movie.options.add_argument(
        "--mute",
        metavar="NAME",
        action="append",
        default=[],
        help="With --animatic, mute this track or group. Repeat as needed. Muting takes precedence over --solo.",
    )
    edition.add_argument(
        "--approved",
        metavar="CUT-ID",
        help="Render a frozen cut and verify its original media. Incompatible with --animatic.",
    )
    for group in (inspect.options, board.options, edition, source):
        group.add_argument(
            "--cut", metavar="CUT-ID", help="Choose a working cut by ID. Defaults to main."
        )
    script = commands.add_parser(
        "screenplay",
        prog="cineyml screenplay",
        syntax="COMMAND",
        description="Read the screenplay in story order.",
        help="View scenes and characters.",
    )
    script.set_defaults(handler=screenplay)
    actions = script.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    listing = actions.add_parser(
        "list",
        prog="cineyml screenplay list",
        syntax="[--json]",
        description="List scene numbers, IDs and headings.",
        help="List scenes.",
    )
    listing.options.add_argument("--json", action="store_true", help="Print scenes as JSON.")
    for action, term, description in (
        ("show", "SCENE-ID", "Read the action and dialogue of one scene."),
        ("character", "CHARACTER-ID", "Show a character's role, appearance, voice and notes."),
    ):
        details = actions.add_parser(
            action,
            prog=f"cineyml screenplay {action}",
            syntax=term,
            description=description,
            help=description,
        )
        details.add_argument("id", help=argparse.SUPPRESS)
    from . import sheet_cli

    sheet_cli.register(commands)
    from . import variant_cli

    variant_cli.register(commands)
    from . import review

    review.register(commands)
    from . import analysis_cache

    analysis_cache.register(commands, parser)
    return parser


def delivery_commands(commands):
    from .output import delivery

    group = commands.add_parser(
        "deliver",
        prog="cineyml deliver",
        syntax="COMMAND",
        help="Deliver a master and an editable timeline.",
        description="Create or verify a delivery with a master, review copy, audio tracks and an OpenTimelineIO edit.",
    )
    actions = group.add_subparsers(
        title="Commands", metavar="COMMAND", dest="action", required=True
    )
    create = actions.add_parser(
        "create",
        prog="cineyml deliver create",
        syntax="CUT-ID [--width N] [--height N] [--fps RATE] [--color-space PROFILE] [--codec FORMAT] [--sample-rate HZ] [--language CODE=TRACK] [--subtitles LANGUAGE] [--bake] [--json]",
        help="Create a delivery.",
        description="Export an approved cut to a new directory. Verify picture, sound, files and checksums before releasing the delivery.",
    )
    create.syntax += " [--variant ID] [--review-encode-profile NAME]"
    create.options.add_argument(
        "--variant",
        metavar="ID",
        help="Deliver the named canvas in this approval. Default recorded project choice.",
    )
    create.options.add_argument(
        "--review-encode-profile",
        metavar="NAME",
        help="Set the MP4 review profile only. Master and WAV formats remain independent.",
    )
    create.add_argument("id", help=argparse.SUPPRESS)
    create.options.add_argument(
        "--width",
        type=int,
        metavar="N",
        help="Master width in pixels. Defaults to the approved width.",
    )
    create.options.add_argument(
        "--height",
        type=int,
        metavar="N",
        help="Master height in pixels. Defaults to the approved height.",
    )
    create.options.add_argument(
        "--fps",
        metavar="RATE",
        help="Target frame rate, such as 24 or 30000/1001. Defaults to the cut's frame rate.",
    )
    create.options.add_argument(
        "--color-space",
        choices=("bt709", "smpte170m"),
        metavar="PROFILE",
        help="Choose bt709 or smpte170m. Defaults to the approved output profile.",
    )
    create.options.add_argument(
        "--codec",
        choices=("ffv1", "prores"),
        default=None,
        metavar="FORMAT",
        help="Use ffv1 for lossless Matroska (default) or prores for ProRes 4444 in MOV.",
    )
    create.options.add_argument(
        "--sample-rate",
        type=int,
        metavar="HZ",
        help="Choose 44100, 48000, 88200, 96000 or 192000 Hz. Defaults to the cut's sample rate.",
    )
    create.options.add_argument(
        "--language",
        metavar="CODE=TRACK",
        action="append",
        default=[],
        help="Export a dialogue track as a separate language WAV, for example en=voice. Repeat for more languages.",
    )
    create.options.add_argument(
        "--subtitles",
        metavar="LANGUAGE",
        action="append",
        default=[],
        help="Include an SRT file for this language. Repeat for more languages.",
    )
    create.options.add_argument(
        "--bake",
        action="store_true",
        help="Replace effects that OTIO cannot represent with rendered media. By default, only report the limitations.",
    )
    check = actions.add_parser(
        "check",
        prog="cineyml deliver check",
        syntax="DELIVERY [--json]",
        help="Verify a delivery.",
        description="Recheck the inventory, approval, files, master profile and checksums without modifying the delivery.",
    )
    check.add_argument("folder", help=argparse.SUPPRESS)
    from . import mastering

    for action in (create, check):
        mastering.flags(action, profile=True)
        action.options.add_argument(
            "--json",
            action="store_true",
            help="Print the project-relative path and full verification report as JSON.",
        )
        action.set_defaults(handler=delivery.execute)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.locations and args.command in ("doctor", "init"):
            raise ProjectError(f"{args.command} does not accept --project.")
        if len(args.locations) > 1 or (
            args.locations and args.command == "validate" and args.directory is not None
        ):
            raise ProjectError("Project directory specified twice. Specify it only once.")
        args.project = args.locations[0] if args.locations else getattr(args, "directory", None)
        from .analysis_cache import invoke

        return invoke(args)
    except ProjectError as exc:
        if args.command in ("sheet", "variant", "review") and getattr(args, "json", False):
            print(
                json.dumps(
                    dict(
                        error=dict(
                            code=args.command.upper() + "_ERROR", message=protected(str(exc))
                        )
                    )
                )
            )
        print(protected(f"Error – {exc}"), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error – File access failed (system error {exc.errno}).", file=sys.stderr)
        return 1
