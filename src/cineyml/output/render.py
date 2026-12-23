"""Film aus der gemeinsamen Schnittliste lokal kodieren."""

from ..cut import arrange
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import destination
from .ffmpeg import Graph
from .report import render_report


def render(directory: str | None, *, animatic=False):
    project = open_project(directory)
    clips, notes, _ = resolve_clips(project, "animatic" if animatic else "film")
    cut = arrange(project, clips, notes)
    graph = Graph(cut, project.manifest.value["render"])
    graph.compose()
    env = graph.preflight()
    report = render_report(project, cut, env)
    with destination(project, animatic=animatic, report=report) as (temporary, target):
        graph.encode(temporary)
    return target, cut, notes
