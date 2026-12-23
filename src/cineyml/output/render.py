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
    **selection,
):
    if (solo or mute) and not animatic:
        raise ProjectError("Solo und Stumm sind nur beim Abhören mit --animatic möglich.")
    if approval and animatic:
        raise ProjectError("Eine abgenommene Fassung erlaubt keine Entwürfe.")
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
        graph.encode(temporary)
    return target, window, notes
