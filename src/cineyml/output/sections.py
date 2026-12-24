"""Verlustfreie Abschnitte schreiben, fortsetzen und in Filmreihenfolge ausgeben."""

import json
import os
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..cut import boundary
from ..media import fingerprint
from ..project.data import ProjectError
from .dependencies import dependencies, digest
from .ffmpeg import Graph, _check_features, _command


def windows(graph, step):
    window = graph.window

    def sample(frame):
        return boundary(frame / window.fps, graph.cut.audio_fps)

    for first in range(window.first_frame, window.end_frame, step):
        stop = min(first + step, window.end_frame)
        yield replace(
            window,
            first_frame=first,
            end_frame=stop,
            first_sample=sample(first),
            end_sample=sample(stop),
        )


def lossless(graph, window, folder):
    # Die Zeitfunktionen benötigen ihren Vorlauf. Erst am Ausgang schneiden.
    piece = Graph(graph.cut, {"width": graph.width, "height": graph.height}, window)
    piece.portable = getattr(graph, "portable", False)
    piece.language = graph.language
    piece.solo, piece.mute = graph.solo, graph.mute
    piece.compose()
    path = folder / "part.nut"
    piece.run_graph(
        folder,
        [
            "-map",
            "[video]",
            "-map",
            "[audio]",
            "-map_metadata",
            "-1",
            "-c:v",
            "ffv1",
            "-level",
            "3",
            "-pix_fmt",
            "yuv444p",
            "-threads",
            "2",
            "-r",
            str(window.fps),
            "-c:a",
            "pcm_f32le",
            "-ar",
            str(graph.cut.audio_fps),
            "-ac",
            "2",
            str(path),
        ],
    )
    return path


def verify(path, window, rate):
    output = _command(
        [
            "ffprobe",
            "-v",
            "error",
            "-f",
            "nut",
            "-protocol_whitelist",
            "file",
            "-of",
            "json",
            "-show_entries",
            "frame=media_type,nb_samples:stream=codec_name,width,height,pix_fmt,sample_rate,channels",
            "-show_frames",
            "-i",
            str(path),
        ]
    )
    try:
        data = json.loads(output)
        video, audio = data["streams"]
        frames = sum(f["media_type"] == "video" for f in data["frames"])
        samples = sum(f.get("nb_samples", 0) for f in data["frames"])
        if (video["codec_name"], video["pix_fmt"], video["width"], video["height"], frames) == (
            "ffv1",
            "yuv444p",
            window.width,
            window.height,
            window.frames,
        ) and (audio["codec_name"], audio["channels"], int(audio["sample_rate"]), samples) == (
            "pcm_f32le",
            2,
            rate,
            window.samples,
        ):
            return
    except ValueError, TypeError, KeyError:
        pass
    raise ProjectError(f"Incomplete section starting at frame {window.first_frame}.")


def locate(root, window, key):
    reason = "missing"
    prefix = f"{window.first_frame}-{window.end_frame}-"
    best = None
    for folder in root.glob(prefix + "*"):
        if folder.is_symlink() or not folder.is_dir():
            continue
        meta = folder / "part.json"
        path = folder / "part.nut"
        if not (meta.is_file() and path.is_file()) or meta.is_symlink() or path.is_symlink():
            reason = "incomplete"
            continue
        try:
            record = json.loads(meta.read_bytes())
            if record["key"] != key:
                changed = sorted(k for k in key if key[k] != record["key"].get(k))
                if best is None or len(changed) < len(best):
                    best = changed
                continue
            if record["sha256"] == fingerprint(path)[1]:
                return path, "verified"
        except ValueError, KeyError, AttributeError, TypeError, OSError:
            pass
        reason = "damaged"
    if reason == "missing" and best:
        reason = "changed " + ", ".join(best)
    return None, reason


def part(graph, window, root, kind, report):
    key = dependencies(graph, report, kind, window)
    path, reason = locate(root, window, key)
    reuse = path is not None
    if not reuse:
        uid = f"{window.first_frame}-{window.end_frame}-{uuid4().hex}"
        with TemporaryDirectory(dir=root) as temp:
            folder = Path(temp)
            video = lossless(graph, window, folder)
            if not getattr(graph, "portable", False):
                verify(video, window, graph.cut.audio_fps)
            complete = folder / "complete"
            complete.mkdir()
            path = complete / "part.nut"
            video.rename(path)
            (complete / "part.json").write_text(
                json.dumps({"key": key, "sha256": fingerprint(path)[1]})
            )
            complete.rename(root / uid)
            path = root / uid / "part.nut"
    return path, dict(
        first_frame=window.first_frame,
        end_frame=window.end_frame,
        first_sample=window.first_sample,
        end_sample=window.end_sample,
        key=digest(key),
        reused=reuse,
        reason=reason,
    )


def raw_args(prefix):
    return [
        "-map",
        "[video]",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv444p",
        "-threads",
        "1",
        prefix + ".yuv",
        "-map",
        "[audio]",
        "-f",
        "f32le",
        "-ac",
        "2",
        prefix + ".pcm",
    ]


def compare(folder, suffix, size, count, offset, unit):
    with (
        (folder / f"original.{suffix}").open("rb") as left,
        (folder / f"joined.{suffix}").open("rb") as right,
    ):
        pos = 0
        while True:
            a, b = left.read(1024 * 1024), right.read(1024 * 1024)
            if a != b:
                k = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                raise ProjectError(f"Mismatch at {unit} {offset + (pos + k) // size}.")
            if not a:
                break
            pos += len(a)
        if pos != count * size:
            raise ProjectError(f"Wrong length at {unit} {offset + pos // size}.")


def join(graph, folder, dest, check):
    window = graph.window
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-f",
        "concat",
        "-safe",
        "1",
        "-protocol_whitelist",
        "file",
        "-i",
        "parts.txt",
        "-filter_complex",
        f"[0:v]settb=expr={1 / window.fps},setpts=N[video];[0:a]asetpts=N/SR/TB[audio]",
    ]
    if check:
        graph.run_graph(folder, raw_args("original"))
        _command(command + raw_args("joined"), cwd=folder)
        compare(
            folder,
            "yuv",
            window.width * window.height * 3,
            window.frames,
            window.first_frame,
            "frame",
        )
        compare(folder, "pcm", 8, window.samples, window.first_sample, "Sample")
    _command(command + graph.mp4(dest), cwd=folder)
    if not getattr(graph, "portable", False):
        graph.verify(dest)


def parallel(pool, windows_list, jobs, compute):
    # Keine neue Arbeit annehmen, bevor die jeweilige Fertigmeldung geprüft ist.
    pending = {}
    results = [None] * len(windows_list)
    items = iter(enumerate(windows_list))

    def fill():
        while len(pending) < jobs:
            index, window = next(items, (None, None))
            if index is None:
                break
            pending[pool.submit(compute, window)] = index

    fill()
    try:
        while pending:
            complete, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in complete:
                results[pending.pop(future)] = future.result()
            fill()
    finally:
        for future in pending:
            future.cancel()
    return results


def sections(project, graph, target, kind, report, step, jobs, check):
    _check_features("-encoders", {"ffv1", "pcm_f32le"}, "Encoder")
    project.check_git()
    if any(
        (project.root / p).is_relative_to(project.output / ".cineyml-sections-v1")
        for p in project.sources | project.metadata
    ):
        raise ProjectError("The section cache must not contain project sources.")
    root = project.output / ".cineyml-sections-v1"
    if project.portable and os.environ.get("CINEYML_SCRATCH"):
        base = Path(os.environ["CINEYML_SCRATCH"])
        if not base.is_dir() or base.resolve() != base or base.is_relative_to(project.root):
            raise ProjectError(
                "Choose an existing absolute scratch directory outside the project without links."
            )
        root = base / ("cineyml-sections-" + digest(str(project.root))[:24])
    if root.is_symlink() or root.resolve() != root:
        raise ProjectError("Invalid link in section cache.")
    root.mkdir(mode=0o700, exist_ok=True)
    windows_list = list(windows(graph, step))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = parallel(pool, windows_list, jobs, lambda w: part(graph, w, root, kind, report))
        rows = []
        lines = []
        for i, (path, row) in enumerate(results):
            name = f"part{i}.nut"
            import errno
            import shutil

            try:
                os.link(path, target.parent / name)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                with path.open("rb") as src, (target.parent / name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            lines.append(f"file '{name}'\n")
            rows.append(row)
    (target.parent / "parts.txt").write_text("".join(lines))
    join(graph, target.parent, target, check)
    report.update(sections=rows, workers=jobs, verified_serial=check)
    return rows
