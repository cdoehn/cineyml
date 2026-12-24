"""WAV-Dateien des Filmprojekts lokal auf Lautheit und Spitzenpegel prüfen."""

import os
import re
import subprocess
from pathlib import Path

from ..media import probe
from ..project.data import Field, ProjectError
from ..project.loader import Project
from ..project.paths import resolve


def _measure(path: Path, ref: Field):
    try:
        media = probe(path)
        if media.mime != "audio/wav" or media.duration is None:
            raise ProjectError("No readable WAV file.")
        with path.open("rb") as stream:
            result = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "info",
                    "-hide_banner",
                    "-nostats",
                    "-nostdin",
                    "-xerror",
                    "-protocol_whitelist",
                    "fd",
                    "-i",
                    "fd:",
                    "-map",
                    "0:a:0",
                    "-af",
                    "ebur128=peak=sample:framelog=verbose",
                    "-f",
                    "null",
                    "-",
                ],
                stdin=stream,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                check=False,
                env={**os.environ, "LC_ALL": "C"},
            )
        summary = result.stderr.decode("utf-8", "replace").rpartition("Summary:")[2]
        loudness = re.search(r"\bI:\s+(-?(?:\d+(?:\.\d+)?|inf)) LUFS", summary)
        peak = re.search(r"Peak:\s+(-?(?:\d+(?:\.\d+)?|inf)) dBFS", summary)
        if result.returncode or not loudness or not peak:
            raise ProjectError("FFmpeg ebur128 analysis failed.")
    except (OSError, ProjectError) as error:
        ref.fail(f"“{ref.value}” — {error}")
    return media.duration, loudness[1], peak[1]


def analyze(project: Project, directory: str):
    ref = Field(directory, "Command line", "directory")
    folder = resolve(project.root, ref)
    if not folder.is_dir():
        ref.fail(f"“{directory}” is not an accessible project directory.")
    rows = []
    for file in sorted(folder.iterdir()):
        if file.suffix.lower() != ".wav":
            continue
        item = Field(file.relative_to(project.root).as_posix(), ref.file, ref.key)
        path = resolve(project.root, item)
        duration, loudness, peak = _measure(path, item)
        rows.append(f"{file.name} · {duration:.6f} s · {loudness} LUFS · {peak} dBFS")
    if not rows:
        ref.fail(f"No WAV files in directory “{directory}”.")
    return rows
