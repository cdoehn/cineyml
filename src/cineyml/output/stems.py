"""Synchrone WAV-Dateien gemeinsam prüfen und veröffentlichen."""

import json
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..cut import arrange
from ..editions import approved
from ..media import fingerprint
from ..project.data import ProjectError
from ..project.loader import open_project
from ..sources import resolve_clips
from .destination import _check_targets
from .ffmpeg import Graph
from .mixer import Mixer
from .report import render_report
from .window import select


def write_stems(project, cut, folder):
    profile = project.manifest.value["render"]
    graph = Graph(cut, profile, select(cut, profile))
    mixer = Mixer(graph)
    outputs = mixer.output(export=True)
    env = graph.preflight()
    args = []
    paths = []
    for name, label in outputs.items():
        path = folder / (name + ".wav")
        paths.append(path)
        args.extend(
            [
                "-map",
                label,
                "-map_metadata",
                "-1",
                "-c:a",
                "pcm_s24le",
                "-ar",
                str(cut.audio_fps),
                "-ac",
                "2",
                str(path),
            ]
        )
    with TemporaryDirectory(dir=folder) as temp:
        graph.run_graph(Path(temp), args)
    files = {}
    for path in paths:
        try:
            with wave.open(str(path)) as f:
                valid = (f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getnframes()) == (
                    2,
                    3,
                    cut.audio_fps,
                    cut.samples,
                )
        except wave.Error, EOFError:
            valid = False
        if not valid:
            raise ProjectError(f"Unerwartete WAV-Ausgabe „{path.name}“.")
        files[path.name] = fingerprint(path)[1]
    report = render_report(project, cut, env)
    report.update(
        first_sample=0,
        channels=["L", "R"],
        bits=24,
        files=files,
        tracks=mixer.settings,
        groups=cut.layout.groups,
        routing=mixer.groups,
    )
    (folder / "mix.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report


def export(args):
    project = (
        approved(args.project, args.approved)
        if args.approved
        else open_project(args.project, args.cut)
    )
    clips, notes, _ = resolve_clips(project, "film")
    cut = arrange(project, clips, notes)
    project.check_git()
    _check_targets(project)
    project.output.mkdir(parents=True, exist_ok=True)
    target = project.output / f"{project.film.stem}.stems-{uuid4().hex}"
    with TemporaryDirectory(dir=project.output) as tmp:
        folder = Path(tmp) / "stems"
        folder.mkdir()
        write_stems(project, cut, folder)
        folder.rename(target)
    for note in notes:
        print("Hinweis ·", note)
    print("Tonspuren erstellt ·", target)
    return 0
