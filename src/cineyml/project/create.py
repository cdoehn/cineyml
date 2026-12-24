"""Ein neues Filmprojekt mit stabiler Kennung vorbereiten."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import git
from .data import ProjectError, write_yaml


def _populate(root: Path, title: str, portable):
    git.initialize(root)
    if portable:
        (root / "assets").mkdir()
        (root / ".cineyml/cache").mkdir(parents=True, mode=0o700)
    for name in () if portable else ("images", "videos", "speech", "sounds", "music"):
        (root / "assets" / "media" / name).mkdir(parents=True)
    (root / "timeline").mkdir()
    (root / "output").mkdir()
    write_yaml(root / "screenplay.yml", {"screenplay": {}, "characters": [], "scenes": []})
    write_yaml(root / "timeline.yml", {"timeline": []})
    write_yaml(
        root / "assets" / "manifest.yml",
        {"assets": [], "media": {}} if portable else {"assets": []},
    )
    write_yaml(
        root / "cineyml.yml",
        {
            "cineyml_version": "2.0" if portable else "1.1",
            "project": {"id": str(uuid4()), "title": title},
            "files": {
                "screenplay": "screenplay.yml",
                "timeline": "timeline.yml",
                "assets": "assets/manifest.yml",
            },
            "storage": {"output_dir": "output"}
            if portable
            else {"media_dir": "assets/media", "output_dir": "output"},
            "render": {
                "output": "output/film.mp4",
                "width": 1920,
                "height": 1080,
                "fps": 25,
                "audio_fps": 48000,
                "strict": False,
            },
        },
    )


def create(directory: str, *, portable=True) -> Path:
    if not directory.strip():
        raise ProjectError("Destination directory must not be blank.")
    if not shutil.which("git"):
        raise ProjectError("Git is missing. Install Git before creating a project.")
    if not shutil.which("ffprobe"):
        raise ProjectError(
            "ffprobe is missing. Media validation requires the Ubuntu ffmpeg package."
        )
    target = Path(directory).resolve()
    if (
        not target.name.strip()
        or target.exists()
        and (not target.is_dir() or any(target.iterdir()))
    ):
        raise ProjectError("Destination in use. Choose a new or empty directory.")
    if portable:
        from ..storage.connection import Registry

        Registry().require()
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".cineyml-") as directory_name:
        staging = Path(directory_name)
        _populate(staging, target.name, portable)
        if not target.exists():
            staging.rename(target)
        else:
            # Auch bei 'init .' muss das Arbeitsverzeichnis erhalten bleiben.
            if any(target.iterdir()):
                raise ProjectError("Project destination is now in use.")
            moved = []
            try:
                for source in sorted(
                    staging.iterdir(), key=lambda entry: entry.name == "cineyml.yml"
                ):
                    destination = target / source.name
                    if os.path.lexists(destination):
                        raise ProjectError("Project destination is now in use.")
                    source.rename(destination)
                    moved.append(destination)
            except BaseException:
                for entry in reversed(moved):
                    entry.rename(staging / entry.name)
                raise
    return target
