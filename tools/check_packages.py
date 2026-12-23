"""Abgleich der distributionsfähigen Dateien mit dem geprüften Quellstand."""

import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
README_LOGO = "docs/branding/cineyml-lichtband.jpg"


def verify_member(name: str):
    path = PurePosixPath(name)
    if path.is_absolute() or {"..", "archiv", ".specroad", ".git", "__pycache__", "media"} & set(
        path.parts
    ):
        raise ValueError(f"Unzulässiger Paketpfad {name}")
    if path.suffix.lower() not in {
        ".json",
        ".txt",
        ".py",
        ".toml",
        ".in",
        ".md",
        ".js",
        ".html",
        ".css",
        ".csd",
        ".cfg",
        "",
    }:
        raise ValueError(f"Unerwartetes Dateiformat im Paket {name}")


def check_packages(directory: Path):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    base = f"cineyml-{version}"
    (wheel,) = directory.glob("*.whl")
    (source,) = directory.glob("*.tar.gz")
    if wheel.name != f"{base}-py3-none-any.whl" or source.name != f"{base}.tar.gz":
        raise ValueError("Paketversion oder Dateiname weicht ab.")
    expected = {
        f.relative_to(ROOT / "src").as_posix(): f.read_bytes()
        for f in (ROOT / "src/cineyml").rglob("*.py")
    }
    with zipfile.ZipFile(wheel) as package:
        members = package.namelist()
        if len(set(members)) != len(members) or package.testzip():
            raise ValueError("Mehrdeutige oder defekte Wheel-Datei.")
        for name in members:
            verify_member(name)
            if name.startswith(f"{base}.dist-info/"):
                continue
            if name not in expected or package.read(name) != expected[name]:
                raise ValueError(f"Unbekannter oder geänderter Inhalt {name}")
        if expected.keys() - set(members):
            raise ValueError("Unvollständiges Wheel.")
        if package.read(f"{base}.dist-info/licenses/LICENSE") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("Lizenz fehlt oder wurde verändert.")
    with tarfile.open(source) as archive:
        files = {}
        for item in archive.getmembers():
            if item.isdir():
                continue
            if not item.isfile() or not item.name.startswith(base + "/"):
                raise ValueError(f"Ungültiger Eintrag {item.name}")
            name = item.name.removeprefix(base + "/")
            if name != README_LOGO:
                verify_member(name)
            if name in files:
                raise ValueError(f"Doppelter Pfad {name}")
            files[name] = item
        required = {
            "README.md",
            README_LOGO,
            "LICENSE",
            "pyproject.toml",
            "example/bahnhof.py",
            "example/produktion.py",
            "example/regie.py",
            "example/gong.csd",
            "example/motiv.csd",
            "spec/specroad.json",
            "spec/generated/CineYML.html",
            "spec/generated/CineYML-Implementierungsplan.html",
        }
        required.update("src/" + name for name in expected)
        for folder in ("tests", "tools", "spec/spec", "spec/profiles", "spec/lesefassung"):
            required.update(
                f.relative_to(ROOT).as_posix()
                for f in (ROOT / folder).rglob("*")
                if f.is_file() and f.suffix in {".py", ".json", ".md", ".css", ".js", ".txt"}
            )
        for name in sorted(required):
            if (
                name not in files
                or archive.extractfile(files[name]).read() != (ROOT / name).read_bytes()
            ):
                raise ValueError(f"Quellpaket stimmt nicht mit {name} überein.")
    print(
        f"CineYML {version} · {len(expected)} Python-Module und {len(required)} Quelldateien geprüft."
    )


if __name__ == "__main__":
    check_packages(Path(sys.argv[1]))
