"""Ein neues Filmprojekt mit stabiler Kennung vorbereiten."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import git
from .data import ProjectError, write_yaml


def _populate(root: Path, title: str):
    git.initialize(root)
    for name in ("images", "videos", "speech", "sounds", "music"):
        (root / "assets" / "media" / name).mkdir(parents=True)
    (root / "timeline").mkdir()
    (root / "output").mkdir()
    write_yaml(root / "screenplay.yml", {"screenplay": {}, "characters": [], "scenes": []})
    write_yaml(root / "timeline.yml", {"timeline": []})
    write_yaml(root / "assets" / "manifest.yml", {"assets": []})
    write_yaml(
        root / "cineyml.yml",
        {
            "cineyml_version": "1.1",
            "project": {"id": str(uuid4()), "title": title},
            "files": {
                "screenplay": "screenplay.yml",
                "timeline": "timeline.yml",
                "assets": "assets/manifest.yml",
            },
            "storage": {"media_dir": "assets/media", "output_dir": "output"},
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


def create(directory: str) -> Path:
    if not directory.strip():
        raise ProjectError("Das Zielverzeichnis darf nicht leer sein.")
    if not shutil.which("git"):
        raise ProjectError("Git fehlt. Installiere Git vor dem Anlegen des Projekts.")
    if not shutil.which("ffprobe"):
        raise ProjectError("ffprobe fehlt. Die Medienprüfung benötigt das Ubuntu-Paket ffmpeg.")
    target = Path(directory).resolve()
    if (
        not target.name.strip()
        or target.exists()
        and (not target.is_dir() or any(target.iterdir()))
    ):
        raise ProjectError("Projektziel ist belegt. Wähle einen neuen oder leeren Ordner.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".cineyml-") as directory_name:
        staging = Path(directory_name)
        _populate(staging, target.name)
        if not target.exists():
            staging.rename(target)
        else:
            # Auch bei 'init .' muss das Arbeitsverzeichnis erhalten bleiben.
            if any(target.iterdir()):
                raise ProjectError("Projektziel ist inzwischen belegt.")
            moved = []
            try:
                for source in sorted(
                    staging.iterdir(), key=lambda entry: entry.name == "cineyml.yml"
                ):
                    destination = target / source.name
                    if os.path.lexists(destination):
                        raise ProjectError("Projektziel ist inzwischen belegt.")
                    source.rename(destination)
                    moved.append(destination)
            except BaseException:
                for entry in reversed(moved):
                    entry.rename(staging / entry.name)
                raise
    return target
