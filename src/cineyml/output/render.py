"""Film aus der gemeinsamen Schnittliste lokal kodieren."""

from ..cut import arrange
from ..editions import approved
from ..project.data import ProjectError
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import destination
from .ffmpeg import Graph
from .report import render_report
from .window import select


def render(
    directory: str | None,
    *,
    animatic=False,
    cut_id=None,
    approval=None,
    solo=(),
    mute=(),
    subtitles=None,
    cache=False,
    jobs=None,
    chunk_frames=None,
    verify_cache=False,
    **selection,
):
    if (solo or mute) and not animatic:
        raise ProjectError("Solo and mute require --animatic monitoring.")
    if jobs is not None and not 1 <= jobs <= 32:
        raise ProjectError("--jobs must be between 1 and 32.")
    if chunk_frames is not None and chunk_frames < 1:
        raise ProjectError("--chunk-frames requires a positive frame count.")
    if approval and animatic:
        raise ProjectError("An approved cut cannot use drafts.")
    project = (
        approved(directory, approval) if approval is not None else open_project(directory, cut_id)
    )
    clips, notes, _ = resolve_clips(project, "animatic" if animatic else "film")
    cut = arrange(project, clips, notes)
    profile = project.manifest.value["render"]
    window = select(cut, profile, **selection)
    graph = Graph(cut, profile, window)
    graph.language = subtitles
    graph.solo, graph.mute = set(solo), set(mute)
    graph.compose()
    env = graph.preflight()
    report = render_report(project, cut, env)
    report["subtitles"] = subtitles
    if solo or mute:
        report["monitor"] = {"solo": sorted(graph.solo), "mute": sorted(graph.mute)}
    kind = "animatic" if animatic else "film"
    if any(selection.get(k) is not None for k in ("shot", "scene", "sequence", "interval")):
        kind += ".section"
    if selection.get("scale") is not None:
        kind += ".small"
    if "." in kind or project.frozen:
        project.check_git()
    report.update(
        frames=window.frames,
        samples=window.samples,
        window={key: value for key, value in vars(window).items() if key != "fps"},
    )
    with destination(project, kind=kind, report=report) as (temporary, target):
        if cache or jobs or chunk_frames or verify_cache:
            from .sections import sections

            rows = sections(
                project,
                graph,
                temporary,
                kind,
                report,
                chunk_frames or 250,
                jobs or 1,
                verify_cache,
            )
            for row in rows:
                status = "reused" if row["reused"] else "recomputed"
                print(
                    f"Frames [{row['first_frame']}, {row['end_frame']}) · {status} · {reason_text(row['reason'])}"
                )
            if verify_cache:
                print("Frames and samples exactly match the sequential render.")
        else:
            graph.encode(temporary)
    return target, window, notes


def reason_text(reason):
    labels = {
        "missing": "missing",
        "incomplete": "incomplete",
        "damaged": "corrupt",
        "verified": "verified",
        "profile": "output profile",
        "pictures": "frames",
        "layers": "layers",
        "look": "color",
        "texts": "text",
        "sound": "audio",
        "tools": "tools",
    }
    return labels.get(reason) or "changed · " + ", ".join(
        labels.get(k, k) for k in reason.removeprefix("changed ").split(", ")
    )
