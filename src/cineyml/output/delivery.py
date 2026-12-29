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


def frozen(directory, name, variant=None):
    project = approved(directory, name)
    from ..variants import activate

    activate(project, variant)
    cfg = project.manifest.value["render"]
    cfg["strict"] = True
    clips, notes, _ = resolve_clips(project, "film")
    cut = arrange(project, clips, notes)
    if (
        any(not c.picture.path or c.picture.status not in ("approved", "direct") for c in clips)
        or cut.layout.issues
    ):
        raise ProjectError("Delivery requires bound original sources.")
    if not project.portable:
        project.check_git()
    _check_targets(project)
    graph = Graph(cut, cfg, select(cut, cfg))
    graph.portable = project.portable
    graph.compose()
    return project, cut, graph, notes


def inventory(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ProjectError(f"Invalid link in delivery · {path.name}.")
        if path.is_dir() or path == folder / "delivery.json":
            continue
        if not path.is_file() or path.stat().st_size == 0:
            raise ProjectError(f"Invalid delivery file · {path.name}.")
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
                "--language requires a single dialogue track per language, such as en=voice."
            )
        languages[code] = name
    return languages


def verify(folder, report, project, cut, graph, target=None):
    if (
        report.get("variant") != project.variant
        or report.get("editorial", {}).get("variant") != project.variant
        or report["approval"] != project.frozen["digest"]
        or report["cut"] != project.cut_id
    ):
        raise ProjectError("Delivery does not match the specified approval.")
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
        raise ProjectError("Missing delivery file · " + ", ".join(sorted(required - actual.keys())))
    for name in actual.keys() | report["files"].keys():
        if name not in actual or actual[name] != report["files"].get(name):
            raise ProjectError(f"Missing or modified delivery file · {name}.")
    edit = json.loads((folder / "edit.otio").read_bytes())
    if edit["metadata"]["cineyml"] != report["editorial"] or edit["name"] != project.cut_id:
        raise ProjectError("Edit and delivery report disagree.")
    verify_edit(edit, project, cut, target or folder)
    if report.get("review_encoding"):
        graph.window = select(
            cut, project.manifest.value["render"], scale=report["review_encoding"]["scale"]
        )
    graph.verify(folder / "review.mp4")
    verify_master(folder / cfg.filename, cfg)
    audio = folder / "mixes" / "mix.wav"
    if pcm_digest(folder / cfg.filename) != pcm_digest(audio):
        raise ProjectError("Master and full mix disagree.")
    for name in actual:
        if name.endswith(".wav") and not name.startswith("editor-audio/"):
            with wave.open(str(folder / name)) as f:
                if (f.getnframes(), f.getsampwidth(), f.getnchannels(), f.getframerate()) != (
                    cfg.samples,
                    3,
                    2,
                    cfg.sample_rate,
                ):
                    raise ProjectError(f"WAV file does not match the profile · {name}.")
    for lang in report["subtitles"]:
        if (folder / f"{lang}.srt").read_text() != srt(cut, lang):
            raise ProjectError(f"Subtitle mismatch · {lang}.")
    for lang, name in report["languages"].items():
        if actual[f"language-{lang}.wav"] != actual[f"mixes/track-{name}.wav"]:
            raise ProjectError(f"Language version mismatch · {lang}.")
    loudness = peak = None
    if not project.portable or report["lufs"] is not None or report["peak_dbfs"] is not None:
        _, loudness, peak = _measure(audio, Field("mix.wav", "Delivery"))
    if report["lufs"] != loudness or report["peak_dbfs"] != peak:
        raise ProjectError("Levels do not match the delivery report.")
    if (
        report["source_duration"] != str(cut.duration)
        or report["source_fps"] != str(cut.fps)
        or report["source_frames"] != cut.frames
        or report["source_samples"] != cut.samples
        or report["start_frame"] != 0
    ):
        raise ProjectError("Cut details do not match the approval.")
    if (
        report["duration"] != str(Fraction(cfg.frames) / Fraction(cfg.fps))
        or report["start_sample"] != 0
        or report["channels"] != ["L", "R"]
        or report["audio_format"] != "pcm_s24le"
    ):
        raise ProjectError("Time or audio format mismatch in report.")


def create(args):
    project, cut, graph, notes = frozen(args.project, args.id, getattr(args, "variant", None))
    from ..mastering import normalize, plan
    from . import quality

    check_plan = plan(project, "delivery", args)
    profile_name = name = getattr(args, "profile", None)
    settings = project.manifest.value.get("mastering", {}).get("profiles", {}).get(name, {})
    video = settings.get("video", {})
    audio_profile = check_plan[2]
    if audio_profile.get("codec", "pcm_s24le") != "pcm_s24le" or video.get("codec", "ffv1") not in (
        "ffv1",
        "prores",
    ):
        raise ProjectError("Delivery requires FFV1 or ProRes with 24-bit PCM.")
    values = {
        k: v for k, v in video.items() if k in ("width", "height", "fps", "color_space", "codec")
    }
    if "sample_rate" in audio_profile:
        values["sample_rate"] = audio_profile["sample_rate"]
    for k, v in values.items():
        if getattr(args, k) not in (None, v):
            raise ProjectError(f"Conflicting profile override for {k}.")
        setattr(args, k, v)
    args.codec = args.codec or "ffv1"
    args.bit_depth = video.get("bit_depth", 10 if args.codec == "prores" else 8)
    normalization = normalize(project, cut, check_plan[2])
    if normalization:
        config = project.manifest.value["render"]
        graph = Graph(cut, config, select(cut, config))
        graph.compose()
    from ..encoding import resolve as encode

    graph.encoding = encode(
        project.manifest.value.get("encoding", {}),
        "review",
        getattr(args, "review_encode_profile", None),
    )
    graph.portable = project.portable
    if float(graph.encoding["scale"]) != 1:
        graph.window = select(cut, project.manifest.value["render"], scale=graph.encoding["scale"])
        graph.graph.clear()
        graph.sources.clear()
        graph.compose()
    cfg = profile(args, cut, project.manifest.value["render"])
    graph.preflight()
    if len(set(args.subtitles)) != len(args.subtitles):
        raise ProjectError("Subtitle language requested more than once.")
    subs = {lang: srt(cut, lang) for lang in args.subtitles}
    dry = Mixer(Graph(cut, project.manifest.value["render"], graph.window))
    dry.signals()
    langs = audio_languages(args.language, dry.groups)
    project.output.mkdir(exist_ok=True, parents=True)
    target = (
        project.output
        / f"delivery-{project.cut_id}-{(project.variant + '-') if project.variant else ''}{uuid4().hex}"
    )
    with TemporaryDirectory(dir=project.output, prefix=".cineyml-") as temp:
        work = Path(temp)
        folder = work / "package"
        folder.mkdir()
        mixes = folder / "mixes"
        mixes.mkdir()
        audio = write_stems(project, cut, mixes, cfg)
        write_master(project, cut, cfg, work, folder)
        graph.encode(work / "review.mp4")
        (work / "review.mp4").rename(folder / "review.mp4")
        for lang, text in subs.items():
            (folder / f"{lang}.srt").write_text(text, encoding="utf-8")
        for lang, name in langs.items():
            shutil.copyfile(mixes / f"track-{name}.wav", folder / f"language-{lang}.wav")
        editorial = Editorial(project, cut, folder, target, args.bake).write(cfg)
        loudness = peak = None
        if not project.portable:
            _, loudness, peak = _measure(mixes / "mix.wav", Field("mix.wav", "Delivery"))
        report = dict(
            format=1,
            cut=project.cut_id,
            variant=project.variant,
            approval=project.frozen["digest"],
            profile=asdict(cfg),
            mastering_profile=profile_name,
            normalization=normalization,
            review_encoding=graph.encoding,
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
        report["checks"] = quality.gate(
            folder / cfg.filename,
            check_plan,
            dict(asdict(cfg), sha256=report["files"][cfg.filename], mix=mixes / "mix.wav"),
        )
        # Auch eine zwischenzeitlich ausgetauschte Quelle verhindert die Freigabe.
        for name, value in [] if project.portable else project.frozen["media"].items():
            current = project.media_path(Field(name, "Approval"))
            if (
                not project.portable
                and current != project.root / name
                or not current.is_file()
                or fingerprint(current)[1] != value
            ):
                raise ProjectError(f"Bound source “{name}” changed during export.")
        if project.portable:
            from ..storage.objects import publish

            try:
                report["objects"] = {
                    file: publish(project, folder / file) for file in report["files"]
                }
            except (ProjectError, OSError) as exc:
                (folder / "delivery.json").write_text(json.dumps(report, indent=2) + "\n")
                folder.rename(target)
                raise ProjectError(
                    f"Local delivery preserved. Retry cineyml media publish {target.relative_to(project.root)}."
                ) from exc
        else:
            verify(folder, report, project, cut, graph, target)
        (folder / "delivery.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        if not project.portable:
            project.check_git()
        folder.rename(target)
    quality.enforce(report["checks"], check_plan, target)
    return report, target.relative_to(project.root).as_posix()


def check(args):
    root = find_root(args.project)
    ref = Field(args.folder, "Command line", "Delivery")
    folder = resolve(root, ref)
    marker = folder / "delivery.json"
    if not marker.is_file() or marker.is_symlink():
        ref.fail("Delivery report is missing or linked.")
    try:
        report = json.loads(marker.read_bytes())
        name = report["cut"]
        if not isinstance(name, str) or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", name):
            raise ValueError
        project, cut, graph, _ = frozen(str(root), name, report.get("variant"))
        if folder == project.output or not folder.is_relative_to(project.output):
            ref.fail("Delivery is outside the output directory.")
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
        ref.fail("Invalid delivery report or files.")
    return report, folder.relative_to(root).as_posix()


def execute(args):
    if args.action == "check" and (args.only or args.checks or args.all or args.profile):
        from ..mastering import plan
        from ..project.loader import open_project
        from . import quality

        project = open_project(args.project)
        path, expected = quality.delivery(project.root, args.folder)
        selected = plan(project, "run", args)
        rows = quality.gate(path, selected, expected)
        print(json.dumps(dict(checks=rows), indent=None if args.json else 2))
        return int(selected[1] and quality.failed(rows))
    report, path = create(args) if args.action == "create" else check(args)
    if args.json:
        print(json.dumps({"directory": path, "report": report}, ensure_ascii=False))
    else:
        print(
            f"Master · {report['profile']['frames']} frames · {report['profile']['samples']} samples per channel · {report['lufs']} LUFS · {report['peak_dbfs']} dBFS"
        )
        for item in report["editorial"]["limitations"]:
            print(
                "OTIO ·",
                ", ".join(item["tracks"] + item["occurrences"]),
                "·",
                ", ".join(item["effects"]),
            )
        if report.get("checks"):
            print(json.dumps(report["checks"], indent=2))
        print("Delivery verified ·" if args.action == "check" else "Delivery created ·", path)
    return 0
