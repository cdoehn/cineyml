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
from .ffmpeg import Graph, _check_features
from .mixer import Mixer
from .report import render_report
from .window import select


def write_stems(project, cut, folder, delivery=None):
    profile = project.manifest.value["render"]
    graph = Graph(cut, profile, select(cut, profile))
    mixer = Mixer(graph)
    outputs = mixer.output(export=True)
    if delivery:
        from .master import resample

        outputs = {
            k: resample(graph, label, f"out{i}", delivery)
            for i, (k, label) in enumerate(outputs.items())
        }
    rate = delivery.sample_rate if delivery else cut.audio_fps
    samples = delivery.samples if delivery else cut.samples
    env = graph.preflight()
    _check_features("-encoders", {"pcm_s24le"}, "Encoder")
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
                str(rate),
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
                    rate,
                    samples,
                )
        except wave.Error, EOFError:
            valid = False
        if not valid:
            raise ProjectError(f"Unexpected WAV output “{path.name}”.")
        files[path.name] = fingerprint(path)[1]
    report = render_report(project, cut, env)
    from ..effects import public

    report.update(
        first_sample=0,
        samples=samples,
        sample_rate=rate,
        channels=["L", "R"],
        bits=24,
        files=files,
        tracks=public(mixer.settings),
        master=public(cut.layout.master),
        groups=public(cut.layout.groups),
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
    from ..mastering import normalize, plan
    from . import quality

    checks = plan(project, "stems", args)
    normalize(project, cut, checks[2])
    if not project.portable:
        project.check_git()
    _check_targets(project)
    project.output.mkdir(parents=True, exist_ok=True)
    target = project.output / f"{project.film.stem}.stems-{uuid4().hex}"
    with TemporaryDirectory(dir=project.output) as tmp:
        folder = Path(tmp) / "stems"
        folder.mkdir()
        write_stems(project, cut, folder)
        rows = quality.gate(folder / "mix.wav", checks)
        folder.rename(target)
    if project.portable:
        from ..storage.objects import publish

        try:
            inventory = {p.name: publish(project, p) for p in target.glob("*.wav")}
        except (ProjectError, OSError) as exc:
            raise ProjectError(
                f"Local WAVs preserved. Retry cineyml media publish {target.relative_to(project.root)}."
            ) from exc
        (target / "objects.json").write_text(json.dumps(inventory))
    if rows:
        print(json.dumps(rows, indent=2))
    quality.enforce(rows, checks, target)
    for note in notes:
        print("Note ·", note)
    print("Audio tracks created ·", target)
    return 0
