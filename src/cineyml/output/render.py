"""Film aus der gemeinsamen Schnittliste lokal kodieren."""

from ..cut import arrange
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import destination
from .ffmpeg import Graph
from .report import render_report
from .window import select


def render(directory: str | None, *, animatic=False, **selection):
    project = open_project(directory)
    clips, notes, _ = resolve_clips(project, "animatic" if animatic else "film")
    cut = arrange(project, clips, notes)
    profile = project.manifest.value["render"]
    window = select(cut, profile, **selection)
    graph = Graph(cut, profile, window)
    graph.compose()
    env = graph.preflight()
    report = render_report(project, cut, env)
    kind = "animatic" if animatic else "film"
    if any(selection.get(k) is not None for k in ("shot", "scene", "sequence", "interval")):
        kind += ".section"
    if selection.get("scale") is not None:
        kind += ".small"
    if "." in kind:
        project.check_git()
    report.update(
        frames=window.frames,
        samples=window.samples,
        window={key: value for key, value in vars(window).items() if key != "fps"},
    )
    with destination(project, kind=kind, report=report) as (temporary, target):
        graph.encode(temporary)
    return target, window, notes
