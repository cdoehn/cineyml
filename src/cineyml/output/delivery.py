"""Ein Abgabeverzeichnis aufbauen und vor sowie nach der Übergabe prüfen."""

import json
import re
import shutil
import wave
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..cut import arrange
from ..editions import approved
from ..media import fingerprint
from ..project.data import Field, ProjectError
from ..project.paths import find_root, resolve
from ..sources import resolve_clips
from .analysis import _measure
from .destination import _check_targets
from .editorial import Editorial, verify_edit
from .ffmpeg import Graph
from .master import Profile, pcm_digest, profile, verify_master, write_master
from .mixer import Mixer
from .stems import write_stems
from .subtitles import srt
from .window import select


def frozen(directory, name):
    project = approved(directory, name)
    cfg = project.manifest.value["render"]
    cfg["strict"] = True
    clips, notes, _ = resolve_clips(project, "film")
    cut = arrange(project, clips, notes)
    if (
        any(not c.picture.path or c.picture.status not in ("approved", "direct") for c in clips)
        or cut.layout.issues
    ):
        raise ProjectError("Für die Abgabe sind ausschließlich gebundene Originalquellen zulässig.")
    project.check_git()
    _check_targets(project)
    graph = Graph(cut, cfg, select(cut, cfg))
    graph.compose()
    return project, cut, graph, notes


def inventory(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ProjectError(f"Unzulässiger Link in der Abgabe · {path.name}.")
        if path.is_dir() or path == folder / "delivery.json":
            continue
        if not path.is_file() or path.stat().st_size == 0:
            raise ProjectError(f"Ungültige Abgabedatei · {path.name}.")
        result[path.relative_to(folder).as_posix()] = fingerprint(path)[1]
    return result


def audio_languages(options, routing):
    languages = {}
    for option in options:
        code, sep, name = option.partition("=")
        if (
            not sep
            or not re.fullmatch(r"[a-z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", code)
            or code in languages
            or routing.get(name) != "dialogue"
        ):
            raise ProjectError(
                "--language benötigt pro Sprache genau eine Angabe wie de=stimme mit einer Dialogspur."
            )
        languages[code] = name
    return languages


def verify(folder, report, project, cut, graph, target=None):
    if report["approval"] != project.frozen["digest"] or report["cut"] != project.cut_id:
        raise ProjectError("Abgabe passt nicht zur angegebenen Abnahme.")
    cfg = Profile(**report["profile"]).check(cut)
    actual = inventory(folder)
    required = {
        cfg.filename,
        "review.mp4",
        "edit.otio",
        "mixes/mix.json",
        *[
            f"mixes/{name}.wav"
            for name in (
                "mix",
                "me",
                "group-dialogue",
                "group-effects",
                "group-ambience",
                "group-music",
            )
        ],
    }
    required.update(f"{lang}.srt" for lang in report["subtitles"])
    required.update(f"language-{lang}.wav" for lang in report["languages"])
    required.update(r["path"] for r in report["editorial"]["replacements"])
    if not required <= actual.keys():
        raise ProjectError("Fehlende Abgabedatei · " + ", ".join(sorted(required - actual.keys())))
    for name in actual.keys() | report["files"].keys():
        if name not in actual or actual[name] != report["files"].get(name):
            raise ProjectError(f"Fehlende oder veränderte Abgabedatei · {name}.")
    edit = json.loads((folder / "edit.otio").read_bytes())
    if edit["metadata"]["cineyml"] != report["editorial"] or edit["name"] != project.cut_id:
        raise ProjectError("Schnittliste und Abgabebericht weichen voneinander ab.")
    verify_edit(edit, project, cut, target or folder)
    graph.verify(folder / "review.mp4")
    verify_master(folder / cfg.filename, cfg)
    audio = folder / "mixes" / "mix.wav"
    if pcm_digest(folder / cfg.filename) != pcm_digest(audio):
        raise ProjectError("Master und Gesamtmischung weichen voneinander ab.")
    for name in actual:
        if name.endswith(".wav") and not name.startswith("editor-audio/"):
            with wave.open(str(folder / name)) as f:
                if (f.getnframes(), f.getsampwidth(), f.getnchannels(), f.getframerate()) != (
                    cfg.samples,
                    3,
                    2,
                    cfg.sample_rate,
                ):
                    raise ProjectError(f"WAV-Datei entspricht nicht dem Profil · {name}.")
    for lang in report["subtitles"]:
        if (folder / f"{lang}.srt").read_text() != srt(cut, lang):
            raise ProjectError(f"Untertitel weichen ab · {lang}.")
    for lang, name in report["languages"].items():
        if actual[f"language-{lang}.wav"] != actual[f"mixes/track-{name}.wav"]:
            raise ProjectError(f"Sprachfassung weicht ab · {lang}.")
    _, loudness, peak = _measure(audio, Field("mix.wav", "Abgabe"))
    if report["lufs"] != loudness or report["peak_dbfs"] != peak:
        raise ProjectError("Pegel weichen vom Abgabebericht ab.")
    if (
        report["source_duration"] != str(cut.duration)
        or report["source_fps"] != str(cut.fps)
        or report["source_frames"] != cut.frames
        or report["source_samples"] != cut.samples
        or report["start_frame"] != 0
    ):
        raise ProjectError("Angaben zur Fassung weichen von der Abnahme ab.")
    if (
        report["duration"] != str(Fraction(cfg.frames) / Fraction(cfg.fps))
        or report["start_sample"] != 0
        or report["channels"] != ["L", "R"]
        or report["audio_format"] != "pcm_s24le"
    ):
        raise ProjectError("Zeitangaben oder Tonformat im Bericht weichen ab.")


def create(args):
    project, cut, graph, notes = frozen(args.project, args.id)
    cfg = profile(args, cut, project.manifest.value["render"])
    graph.preflight()
    if len(set(args.subtitles)) != len(args.subtitles):
        raise ProjectError("Untertitelsprache mehrfach angefordert.")
    subs = {lang: srt(cut, lang) for lang in args.subtitles}
    dry = Mixer(Graph(cut, project.manifest.value["render"], graph.window))
    dry.signals()
    langs = audio_languages(args.language, dry.groups)
    project.output.mkdir(exist_ok=True, parents=True)
    target = project.output / f"delivery-{project.cut_id}-{uuid4().hex}"
    with TemporaryDirectory(dir=project.output, prefix=".cineyml-") as temp:
        work = Path(temp)
        folder = work / "package"
        folder.mkdir()
        write_master(project, cut, cfg, work, folder)
        graph.encode(work / "review.mp4")
        (work / "review.mp4").rename(folder / "review.mp4")
        mixes = folder / "mixes"
        mixes.mkdir()
        audio = write_stems(project, cut, mixes, cfg)
        for lang, text in subs.items():
            (folder / f"{lang}.srt").write_text(text, encoding="utf-8")
        for lang, name in langs.items():
            shutil.copyfile(mixes / f"track-{name}.wav", folder / f"language-{lang}.wav")
        editorial = Editorial(project, cut, folder, target, args.bake).write(cfg)
        _, loudness, peak = _measure(mixes / "mix.wav", Field("mix.wav", "Abgabe"))
        report = dict(
            format=1,
            cut=project.cut_id,
            approval=project.frozen["digest"],
            profile=asdict(cfg),
            duration=str(Fraction(cfg.frames) / Fraction(cfg.fps)),
            source_duration=str(cut.duration),
            source_fps=str(cut.fps),
            source_frames=cut.frames,
            source_samples=cut.samples,
            start_sample=0,
            start_frame=0,
            channels=["L", "R"],
            audio_format="pcm_s24le",
            lufs=loudness,
            peak_dbfs=peak,
            languages=langs,
            subtitles=list(subs),
            editorial=editorial,
            files=inventory(folder),
            versions=audio["versions"],
            notes=notes,
        )
        # Auch eine zwischenzeitlich ausgetauschte Quelle verhindert die Freigabe.
        for name, value in project.frozen["media"].items():
            current = project.media_path(Field(name, "Abnahme"))
            if (
                current != project.root / name
                or not current.is_file()
                or fingerprint(current)[1] != value
            ):
                raise ProjectError(
                    f"Gebundene Quelle „{name}“ wurde während der Ausgabe verändert."
                )
        verify(folder, report, project, cut, graph, target)
        (folder / "delivery.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        project.check_git()
        folder.rename(target)
    return report, target.relative_to(project.root).as_posix()


def check(args):
    root = find_root(args.project)
    ref = Field(args.folder, "Kommandozeile", "Abgabe")
    folder = resolve(root, ref)
    marker = folder / "delivery.json"
    if not marker.is_file() or marker.is_symlink():
        ref.fail("Abgabebericht fehlt oder ist verlinkt.")
    try:
        report = json.loads(marker.read_bytes())
        name = report["cut"]
        if not isinstance(name, str) or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", name):
            raise ValueError
        project, cut, graph, _ = frozen(str(root), name)
        if folder == project.output or not folder.is_relative_to(project.output):
            ref.fail("Abgabe liegt außerhalb des Ausgabeordners.")
        if report["format"] != 1:
            raise ValueError
        verify(folder, report, project, cut, graph)
    except ProjectError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        ZeroDivisionError,
        wave.Error,
        EOFError,
    ):
        ref.fail("Abgabebericht oder Ausgabedateien sind ungültig.")
    return report, folder.relative_to(root).as_posix()


def execute(args):
    report, path = create(args) if args.action == "create" else check(args)
    if args.json:
        print(json.dumps({"directory": path, "report": report}, ensure_ascii=False))
    else:
        print(
            f"Master · {report['profile']['frames']} Bilder · {report['profile']['samples']} Samples je Kanal · {report['lufs']} LUFS · {report['peak_dbfs']} dBFS"
        )
        for item in report["editorial"]["limitations"]:
            print(
                "OTIO ·",
                ", ".join(item["tracks"] + item["occurrences"]),
                "·",
                ", ".join(item["effects"]),
            )
        print("Abgabe geprüft ·", path)
    return 0
