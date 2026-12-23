"""Lokale Synthese im eigenen Dateisystem und Netzwerk-Namensraum."""

import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ..project.data import ProjectError
from ..project.paths import resolve
from .adapters import Reply, Result

BUNDLE = "libcsound64.so.7.0"


def program_file(project, field):
    path = resolve(project.root, field)
    if path.suffix.lower() != ".csd" or not path.is_file() or path.stat().st_nlink != 1:
        field.fail("Erwarte eine eigene Csound-Datei mit der Endung .csd im Projekt.")
    project.metadata.add(path.relative_to(project.root))
    return path


def program_snapshot(project, route, job):
    if "content" not in job.value:
        job.fail("content.program fehlt.")
    key = job["content"]["program"].text()
    if key not in route.value["programs"]:
        job.fail("Klangprogramm fehlt im Profil.")
    path = program_file(project, route["programs"][key])
    try:
        raw = path.read_bytes()
        source = raw.decode()
    except UnicodeError, OSError:
        job.fail("Das Klangprogramm muss als UTF-8-Text lesbar sein.")
    if (
        not source.strip()
        or "\0" in source
        or re.search(r"<CsOptions>\s*(?!\s*</CsOptions>)\S", source, re.I)
    ):
        job.fail(
            "Leeres Klangprogramm oder unzulässige CsOptions. Verwende einen leeren Optionsblock."
        )
    params = job.value.get("parameters", {})
    if not isinstance(params, dict):
        job.fail("Parameter als Zuordnung angeben.")
    for name, value in params.items():
        if (
            not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,62}", name)
            or type(value) not in (int, float)
            or name in ("duration_seconds", "take")
        ):
            job.fail("Klangparameter benötigen einen Makronamen und eine Zahl.")
    return {
        "program": {
            "id": key,
            "path": path.relative_to(project.root).as_posix(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "source": source,
        },
        "synthesis_parameters": params,
    }


def _runtime():
    binary = shutil.which("csound")
    if not binary:
        raise ProjectError("Csound 7 fehlt im Suchpfad.")
    binary = Path(binary).resolve()
    if not (binary.parent / BUNDLE).is_file() or not (binary.parent / "plugins").is_dir():
        raise ProjectError(
            "Erwarte das Linux-Paket von Csound 7 mit Bibliothek und plugins neben csound."
        )
    if not Path("/usr/bin/bwrap").is_file() or not Path("/usr/bin/strace").is_file():
        raise ProjectError("Für die Zugriffsbeschränkung fehlen bubblewrap oder strace.")
    return binary


def _check_access(trace, files):
    """Erkenne auch vom Klangprogramm tolerierte fehlgeschlagene Leseversuche."""
    started = False
    for line in trace.splitlines():
        if 'openat(AT_FDCWD, "program.csd", O_RDONLY)' in line:
            started = True
        if not started:
            continue
        match = re.search(
            r'(openat2?|open|creat|stat|lstat|access|newfstatat|execve|unlink|rename|mkdir|readlink)\((?:[^"]*?, )?"([^"]*)"',
            line,
        )
        if not match:
            continue
        name = match[2]
        if name in files or name in {"/work/" + p for p in files}:
            continue
        if (
            match[1] in ("openat", "newfstatat", "stat")
            and ".." not in Path(name).parts
            and re.fullmatch(
                r"(?:(?:/usr)?/lib(?:/x86_64-linux-gnu)?/|/libcs/|/plugins/?|/etc/ld\.so\.cache|/usr/local/lib/csound/plugins64-7\.0|/(__w/csound/csound/build)/|(?:glibc-hwcaps/)?(?:x86-64-v[234]/)?lib[^/]*\.so)[\w./+-]*",
                name,
            )
            and "O_WRONLY" not in line
            and "O_RDWR" not in line
        ):
            continue
        raise ProjectError("Csound versucht einen nicht freigegebenen Dateizugriff.")
    if not started:
        raise ProjectError("Dateizugriffe des Klangprogramms konnten nicht überprüft werden.")


def _synthesize(binary, folder, files, arguments):
    # Keine Projektordner, Geräteknoten, Netzverbindungen oder Zugangsdaten einbinden.
    command = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--ro-bind",
        "/usr/bin/strace",
        "/trace",
        "--ro-bind",
        str(binary),
        "/cs",
        "--ro-bind",
        str(binary.parent / BUNDLE),
        "/libcs/" + BUNDLE,
        "--ro-bind",
        str(binary.parent / "plugins"),
        "/plugins",
        "--setenv",
        "LD_LIBRARY_PATH",
        "/libcs",
    ]
    for lib in (
        "ld-linux-x86-64.so.2",
        "libc.so.6",
        "libm.so.6",
        "libpthread.so.0",
        "libdl.so.2",
        "libtinfo.so.6",
        "libgcc_s.so.1",
        "libstdc++.so.6",
        "libunwind.so.8",
        "libunwind-ptrace.so.0",
        "libunwind-x86_64.so.8",
        "liblzma.so.5",
        "libdw.so.1",
        "libelf.so.1",
        "libbz2.so.1.0",
        "libzstd.so.1",
        "libz.so.1",
        "libcap.so.2",
    ):
        path = Path("/usr/lib/x86_64-linux-gnu") / lib
        if path.is_file():
            command += ["--ro-bind", str(path), "/lib/x86_64-linux-gnu/" + lib]
    command += [
        "--symlink",
        "/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2",
        "/lib64/ld-linux-x86-64.so.2",
    ]
    for name in files:
        command += [
            "--bind" if name == "take.wav" else "--ro-bind",
            str(folder / name),
            "/work/" + name,
        ]
    command += [
        "--chdir",
        "/work",
        "--remount-ro",
        "/",
        "--",
        "/trace",
        "-f",
        "-qq",
        "-s",
        "4096",
        "-e",
        "trace=%file",
        "/cs",
        "--opcode-dir=/plugins",
        "-d",
        "-m0",
        "-W",
        "-o",
        "take.wav",
        *arguments,
        "program.csd",
    ]
    try:
        result = subprocess.run(
            command,
            cwd=folder,
            env={"LC_ALL": "C"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=180,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        raise ProjectError(
            "Csound konnte nicht isoliert ausgeführt werden oder die Zeit ist abgelaufen."
        ) from None
    trace = result.stderr.decode(errors="replace")
    version = re.search(r"--Csound version (7\.\d+(?:\.\d+)?)", trace)
    if result.returncode or not version:
        raise ProjectError(
            "Csound 7 oder die Zugriffsbeschränkung meldet einen Fehler. Prüfe Installation und Programm."
        )
    _check_access(trace, files)
    return version[1]


class Csound:
    operations = frozenset({"sound.synthesize"})

    def validate(self, request, *, ready):
        if request["output_format"] not in (None, "wav") or set(request["parameters"]) - {
            "duration_seconds"
        }:
            raise ProjectError("Csound unterstützt WAV und duration_seconds.")
        if any(ref["role"] != "source_audio" for ref in request["resolved_inputs"]):
            raise ProjectError("Csound benötigt freigegebene Samples mit der Rolle source_audio.")
        if ready:
            _runtime()
        return dict(output_format="wav", **request["synthesis_parameters"], **request["parameters"])

    def submit(self, request, order, inputs):
        binary = _runtime()
        params = (
            request["synthesis_parameters"]
            | request["parameters"]
            | {"take": len(request["orders"])}
        )
        arguments = [f"--{scope}macro:{k}={v}" for k, v in params.items() for scope in ("o", "s")]
        with TemporaryDirectory(prefix="cineyml-csound-") as directory:
            folder = Path(directory)
            (folder / "program.csd").write_text(request["program"]["source"], encoding="utf-8")
            (folder / "take.wav").touch()
            files = ["program.csd", "take.wav"]
            for i, data in enumerate(inputs, 1):
                name = f"sample_{i}"
                (folder / name).write_bytes(data)
                files.append(name)
            version = _synthesize(binary, folder, files, arguments)
            order["csound_version"] = request["csound_version"] = version
            order["parameters"] = params
            data = (folder / "take.wav").read_bytes()
            if data[:4] not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
                raise ProjectError("Csound hat keine WAV-Datei erzeugt.")
            return Reply("completed", outputs=[Result("take", data)])

    def status(self, request, order):
        return Reply("failed", error="Lokale Synthese beendet.")

    def collect(self, output):
        return output.content
