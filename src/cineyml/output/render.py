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
        raise ProjectError("Solo und Stumm sind nur beim Abhören mit --animatic möglich.")
    if jobs is not None and not 1 <= jobs <= 32:
        raise ProjectError("--jobs muss zwischen 1 und 32 liegen.")
    if chunk_frames is not None and chunk_frames < 1:
        raise ProjectError("--chunk-frames benötigt eine positive Bildanzahl.")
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
                status = "wiederverwendet" if row["reused"] else "neu berechnet"
                print(
                    f"Bilder [{row['first_frame']}, {row['end_frame']}) · {status} · {reason_text(row['reason'])}"
                )
            if verify_cache:
                print("Bild- und Samplefolge stimmen exakt mit der seriellen Ausgabe überein.")
        else:
            graph.encode(temporary)
    return target, window, notes


def reason_text(reason):
    labels = {
        "missing": "fehlt",
        "incomplete": "unvollständig",
        "damaged": "beschädigt",
        "verified": "geprüft",
        "profile": "Ausgabeprofil",
        "pictures": "Bilder",
        "layers": "Ebenen",
        "look": "Farbe",
        "texts": "Texte",
        "sound": "Ton",
        "tools": "Werkzeuge",
    }
    return labels.get(reason) or "geändert · " + ", ".join(
        labels.get(k, k) for k in reason.removeprefix("changed ").split(", ")
    )
