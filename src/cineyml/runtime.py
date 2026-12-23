"""Die für CineYML sichtbaren Medienwerkzeuge prüfen, ohne einen Film zu öffnen."""

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    status: str
    version: str | None = None


def probe(name: str) -> Tool:
    executable = shutil.which(name)
    if executable is None:
        return Tool("missing")
    try:
        process = subprocess.run(
            [executable, "-version"],
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except subprocess.TimeoutExpired:
        return Tool("timeout")
    except OSError:
        return Tool("failed")

    first_line = process.stdout.partition(b"\n")[0].decode("ascii", errors="replace")
    match = re.match(rf"^{name} version ([0-9][a-zA-Z0-9.+:~_-]*)(?:\s|$)", first_line)
    if process.returncode or not match:
        return Tool("failed")
    return Tool("ok", match[1])


@dataclass(frozen=True)
class Environment:
    python: str
    ffmpeg: Tool
    ffprobe: Tool

    @property
    def ok(self) -> bool:
        return self.ffmpeg.status == self.ffprobe.status == "ok"


def inspect_environment() -> Environment:
    return Environment(platform.python_version(), probe("ffmpeg"), probe("ffprobe"))
