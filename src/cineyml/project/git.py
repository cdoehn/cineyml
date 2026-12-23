"""Git-Ausschlüsse des Films unabhängig von persönlichen Einstellungen prüfen."""

import os
import shutil
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from .data import ProjectError

IGNORE = """/assets/media/
/output/
.cineyml/
.env
.env.*
credentials.*
*.key
*.log
*.tmp
*.part
__pycache__/
*.png
*.jpg
*.jpeg
*.webp
*.gif
*.wav
*.mp3
*.flac
*.aac
*.ogg
*.mp4
*.mov
*.mkv
*.webm
"""


def git(root: Path, *args, data=None, output=subprocess.PIPE) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_OPTIONAL_LOCKS="0",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
    )
    try:
        result = subprocess.run(
            ["git", "-c", "core.excludesFile=" + os.devnull, "-c", "core.fsmonitor=false", *args],
            cwd=root,
            env=env,
            input=data,
            stdout=output,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        raise ProjectError("Git ist nicht verfügbar.") from exc
    if result.returncode and not ("check-ignore" in args and result.returncode == 1):
        raise ProjectError("Git konnte die Projektdateien oder den Index nicht verarbeiten.")
    return result.stdout


def initialize(root: Path):
    git(root, "init", "--quiet", "--template=", ".")
    (root / ".gitignore").write_text(IGNORE, encoding="utf-8")


def _working_files(root: Path):
    def on_error(error):
        raise ProjectError("Ein Projektverzeichnis ist nicht lesbar.") from error

    for folder, directories, files in root.walk(on_error=on_error):
        if folder == root and ".git" in directories:
            directories.remove(".git")
        for filename in files:
            path = folder / filename
            if stat.S_ISREG(path.lstat().st_mode):
                yield path.relative_to(root)


def _ignored(root: Path, names: set[str]) -> set[Path]:
    # Ein leeres Git-Verzeichnis isoliert die Prüfung auch von .git/info/exclude
    # und funktioniert vor dem ersten Commit sowie ohne vorhandenen Index.
    with TemporaryDirectory() as temp:
        git(root, "init", "--bare", "--quiet", "--template=", temp)
        ignored = git(
            root,
            f"--git-dir={temp}",
            f"--work-tree={root}",
            "check-ignore",
            "--no-index",
            "-z",
            "--stdin",
            data=b"".join(os.fsencode(name) + b"\0" for name in sorted(names)),
        )
    return {Path(os.fsdecode(path)) for path in ignored.split(b"\0") if path}


def _has_media(stream) -> bool:
    # Die Eingabe stammt nur aus dem bereits geöffneten Datenstrom. Auch
    # Wiedergabelisten können keine weiteren Dateien oder URLs nachladen.
    prefix = stream.read(64)
    if not prefix:
        return False
    if prefix.startswith(
        (
            b"\x89PNG\r\n\x1a\n",
            b"\xff\xd8\xff",
            b"GIF87a",
            b"GIF89a",
            b"fLaC",
            b"OggS",
            b"\x1aE\xdf\xa3",
        )
    ):
        return True
    if prefix[:4] in (b"RIFF", b"RF64") and prefix[8:12] in (b"WAVE", b"AVI ", b"WEBP"):
        return True
    if prefix[4:8] in (b"ftyp", b"moov", b"mdat"):
        return True
    stream.seek(0)
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                "-i",
                "pipe:0",
            ],
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectError("Medienprüfung mit ffprobe fehlgeschlagen.") from exc
    return any(s.split(b",", 1)[0] in (b"video", b"audio") for s in result.stdout.splitlines())


def _index_media(root: Path, folders: set[Path], references: set[Path]):
    control = root / ".git"
    if control.is_symlink() or (control.exists() and not control.is_dir()):
        raise ProjectError(".git — Erwarte ein eigenes Git-Verzeichnis im Projekt.")
    if not control.exists():
        return
    if (control / "index").is_symlink():
        raise ProjectError(".git/index — Ein verlinkter Index ist nicht zulässig.")
    options = (f"--git-dir={control}", f"--work-tree={root}")
    entries = git(root, *options, "ls-files", "--stage", "-z")
    for record in entries.split(b"\0"):
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, digest, _ = header.split()
        path = Path(os.fsdecode(name))
        if path in references or any(path.is_relative_to(folder) for folder in folders):
            yield path
        elif mode.startswith(b"100"):
            with TemporaryFile(buffering=0) as blob:
                git(root, *options, "cat-file", "blob", digest.decode("ascii"), output=blob)
                blob.seek(0)
                if _has_media(blob):
                    yield path


def check_exclusions(root: Path, folders: set[Path], references: set[Path], metadata: set[Path]):
    if not shutil.which("git"):
        raise ProjectError("Git fehlt. Installiere Git zur Prüfung des Filmprojekts.")
    files = set(_working_files(root))
    probes = {folder / ".cineyml-probe" for folder in folders}
    # Nach einem Clone fehlen leere und ignorierte Verzeichnisse. Die
    # Endung "/" lässt Git auch dann die Regel für Verzeichnisse prüfen.
    checks = {os.fspath(item) for item in files | references | metadata | probes}
    checks.update(f"{folder}/" for folder in folders)
    ignored = _ignored(root, checks)
    problems = []
    for path in sorted(folders):
        if path not in ignored or path / ".cineyml-probe" not in ignored:
            problems.append(
                f"{path}/ — Ausschluss des Medien- oder Ausgabeordners fehlt in .gitignore."
            )
    for name in sorted(metadata & ignored):
        problems.append(f"{name} — Projektdatei wird durch .gitignore ausgeschlossen.")
    for name in sorted((files | references) - ignored):
        if name in references:
            problems.append(f"{name} — Git-Ausschluss der referenzierten Mediendatei fehlt.")
        else:
            with (root / name).open("rb", buffering=0) as stream:
                if _has_media(stream):
                    problems.append(f"{name} — Medieninhalt ohne Git-Ausschluss.")
    for name in _index_media(root, folders, references):
        problems.append(f"{name} — Mediendatei ist bereits im Git-Index erfasst.")
    if problems:
        raise ProjectError("\n".join(problems))
