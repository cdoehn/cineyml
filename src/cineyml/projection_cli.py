"""Read a single local homography or check the complete movement without rendering."""

import json
import sys
from fractions import Fraction

from .cut import arrange
from .editions import approved
from .generation.adapters import protected
from .homography import UNIT
from .project.data import ProjectError
from .project.loader import open_project
from .sources import resolve_clips


def _inspect(args):
    project = (
        approved(args.project, args.approved, metadata_only=True)
        if args.approved is not None
        else open_project(args.project, args.cut)
    )
    project.metadata_only = project.portable
    # A draft may have a different length and is not bound by a frozen film.
    purpose = "film" if project.frozen else "validate"
    clips, notes, _ = resolve_clips(project, purpose, inspect_only=True)
    cut = arrange(project, clips, notes)
    if args.shot is not None:
        candidates = [
            (p.homography, p.end_frame - p.first_frame, 0)
            for p in cut.placements
            if p.clip.shot.id == args.shot
        ]
        kind, ident = "shot", args.shot
    else:
        candidates = [
            (p.homography, p.stop - p.first, p.first - p.plane_start)
            for p in cut.layout.video
            if p.name == args.layer
        ]
        kind, ident = "layer", args.layer
    if len(candidates) != 1:
        raise ProjectError(f"Expected one visible {kind} with ID “{ident}”.")
    plane, count, offset = candidates[0]
    if plane is None:
        raise ProjectError(f"No homography on {kind} “{ident}”.")
    if not 0 <= args.frame < count:
        raise ProjectError(f"Frame for “{ident}” must be between 0 and {count - 1}.")
    if args.all_frames:
        plane.check_frames(offset, count, cut.fps)
    t = Fraction(args.frame + offset, cut.fps)
    projection = plane.at(t)
    return dict(
        cut=project.cut_id,
        approved=args.approved,
        **{kind: ident},
        frame=args.frame,
        frames=count,
        checked_frames=count if args.all_frames else 1,
        time_seconds=float(t),
        fps=str(cut.fps),
        width=plane.width,
        height=plane.height,
        source_corners=UNIT,
        corners=projection.corners,
        matrix=projection.matrix,
        fill=plane.fill,
        mode=plane.mode,
    )


def execute(args):
    try:
        result = _inspect(args)
    except ProjectError as exc:
        if not args.json:
            raise
        print(
            json.dumps({"type": "ProjectError", "error": protected(str(exc))}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    if args.json:
        print(json.dumps(result, allow_nan=False, ensure_ascii=False))
    else:
        name = result.get("shot", result.get("layer"))
        print(
            f"{name} · frame {args.frame} · {result['time_seconds']:.9g} s · {result['checked_frames']} of {result['frames']} frames checked"
        )
        print("Destination corners (TL, TR, BR, BL)", json.dumps(result["corners"]))
        print("Normalized source-to-canvas matrix")
        for row in result["matrix"]:
            print("  ".join(f"{n: .10g}" for n in row))
    return 0


def register(actions):
    p = actions.add_parser(
        "homography",
        prog="cineyml inspect homography",
        syntax="(--shot ID | --layer ID) [--frame N] [--all-frames] [--cut ID | --approved ID] [--json]",
        description="Read projected corners and the 3×3 matrix of a still or video without rendering.",
    )
    target = p.options.add_mutually_exclusive_group(required=True)
    target.add_argument("--shot", metavar="ID", help="Shot occurrence with a homography.")
    target.add_argument("--layer", metavar="ID", help="Visible video layer with a homography.")
    version = p.options.add_mutually_exclusive_group()
    version.add_argument(
        "--cut", metavar="ID", help="Working cut with preview candidates. Defaults to main."
    )
    version.add_argument("--approved", metavar="ID", help="Use a frozen cut and its bound media.")
    p.options.add_argument(
        "--frame",
        metavar="N",
        type=int,
        default=0,
        help="Local output frame, starting at zero. Defaults to 0.",
    )
    p.options.add_argument(
        "--all-frames",
        action="store_true",
        help="Check every visible frame and report the requested matrix once.",
    )
    p.options.add_argument(
        "--json",
        action="store_true",
        help="Print a JSON report. Geometry errors use JSON on stderr.",
    )
    p.set_defaults(handler=execute)
