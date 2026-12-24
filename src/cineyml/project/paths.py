"""Ein einheitlicher Projektstamm für jede gespeicherte Referenz."""

import os
import stat
from collections import deque
from pathlib import Path

from .data import Field, ProjectError


def find_root(directory: str | None) -> Path:
    if directory is not None and not directory.strip():
        raise ProjectError("Project path cannot be empty.")
    try:
        start = Path(directory or ".").resolve(strict=True)
        for folder in [start] if directory else (start, *start.parents):
            marker = folder / "cineyml.yml"
            if marker.is_symlink() or marker.exists():
                return folder
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProjectError("Project directory inaccessible.") from exc
    raise ProjectError("No film project found. The project directory must contain cineyml.yml.")


def resolve(root: Path, ref: Field) -> Path:
    """Auch unvollständige Ziele prüfen, ohne einem Link nach außen zu folgen."""
    name = ref.text()
    remaining = deque(Path(name).parts)
    current = root
    links = 0

    def reject():
        ref.fail(f"Path “{name}” is invalid. Use a relative path inside the project directory.")

    if Path(name).is_absolute():
        reject()
    try:
        while remaining:
            part = remaining.popleft()
            if part == "..":
                if current == root:
                    reject()
                current = current.parent
                continue
            if part == ".git":
                reject()
            target = current / part
            try:
                mode = target.lstat().st_mode
            except FileNotFoundError:
                current = target
                continue
            if stat.S_ISLNK(mode):
                links += 1
                if links > 40:
                    reject()
                destination = Path(os.readlink(target))
                if destination.is_absolute():
                    if not destination.is_relative_to(root):
                        reject()
                    current = root
                    destination = destination.relative_to(root)
                remaining.extendleft(reversed(destination.parts))
            else:
                if remaining and not stat.S_ISDIR(mode):
                    reject()
                if not stat.S_ISDIR(mode) and not stat.S_ISREG(mode):
                    reject()
                current = target
    except OSError as exc:
        raise ProjectError(f"{ref.file} · {ref.key} — Path “{name}” inaccessible.") from exc
    return current
