"""Portable dictionaries and verified local materialization."""

import hashlib
import mimetypes
import os
import re
from contextvars import ContextVar
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..media import fingerprint, probe
from ..project.data import Field, ProjectError, sync_directory
from .connection import Registry, call, check_name


def describe(path, name=None):
    if not path.is_file() or path.is_symlink():
        raise ProjectError("Use a regular import file.")
    size, digest = fingerprint(path)
    try:
        info = probe(path)
        return description(info, size, digest, Path(name or path.name).name)
    except ProjectError:
        ext = Path(name or path.name).suffix[1:].lower()
        with path.open("rb") as stream:
            if stream.read(5) == b"%PDF-":
                ext = "pdf"
        if not re.fullmatch("[a-z0-9]{1,16}", ext):
            ext = "bin"
        kind = "file"
        mime = mimetypes.guess_type("x." + ext)[0] or "application/octet-stream"
    return dict(
        sha256=digest,
        size_bytes=size,
        kind=kind,
        mime_type=mime,
        extension=ext,
        name=Path(name or path.name).name,
    )


def description(info, size, digest, name):
    return dict(
        sha256=digest,
        size_bytes=size,
        kind=info.kind,
        mime_type=info.mime,
        extension=info.extension,
        name=name,
        properties=info.properties,
        frame_count=info.frame_count,
        frame_rate=str(info.frame_rate) if info.frame_rate else None,
        exact_duration=str(info.exact_duration) if info.exact_duration else None,
    )


def validate(records):
    if not isinstance(records, dict):
        raise ProjectError("Expected a media dictionary.")
    for name, item in records.items():
        check_name(name)
        ref = Field(item, "Media dictionary", name)
        ref.fields(
            ("sha256", "size_bytes", "kind", "extension", "mime_type"),
            ("name", "properties", "frame_count", "frame_rate", "exact_duration"),
        )
        if (
            not re.fullmatch("[0-9a-f]{64}", ref["sha256"].text())
            or not re.fullmatch("[a-z0-9]{1,16}", ref["extension"].text())
            or type(item["size_bytes"]) is not int
            or item["size_bytes"] < 0
            or ref["kind"].text() not in ("image", "video", "audio", "file")
        ):
            ref.fail("Invalid media identity or extension.")
        ref["mime_type"].text()
        if "name" in item:
            ref["name"].text()


def record(project, name):
    if project.dictionary is None:
        project.dictionary = project.document(project.file("assets")).value.get("media", {})
        validate(project.dictionary)
    if name not in project.dictionary:
        raise ProjectError(f"Unknown media ID {name}. Run cineyml media import FILE --id ID.")
    return project.dictionary[name]


def details(project, name):
    from fractions import Fraction

    from ..media import Media

    row = record(project, name)
    try:
        if row["kind"] == "file":
            raise ValueError

        def number(key):
            return Fraction(row[key]) if row.get(key) else None

        return Media(
            row["kind"],
            row["mime_type"],
            row["extension"],
            row["properties"],
            number("exact_duration"),
            row.get("frame_count"),
            number("frame_rate"),
        )
    except (TypeError, KeyError, ValueError, ZeroDivisionError) as exc:
        raise ProjectError(
            f"Missing media metadata for {name}. Import the original again."
        ) from exc


def scratch(project):
    value = os.environ.get("CINEYML_SCRATCH")
    if not value:
        return None
    base = Path(value)
    if not base.is_dir() or base.resolve() != base or base.is_relative_to(project.root):
        raise ProjectError(
            "Choose an existing absolute scratch directory outside the project without links."
        )
    return base


# Restore validates against the extracted originals before any server contact.
restoring = ContextVar("cineyml_restoring", default=False)


def cache_dir(project):
    base = None if restoring.get() else scratch(project)
    if base is None:
        return project.media
    key = hashlib.sha256(os.fsencode(project.root)).hexdigest()[:24]
    folder = base / ("cineyml-media-" + key)
    if (
        folder.resolve() != folder
        or folder.is_symlink()
        or (
            folder.exists()
            and (
                not folder.is_dir()
                or folder.stat().st_uid != os.getuid()
                or folder.stat().st_mode & 0o077
            )
        )
    ):
        raise ProjectError("Use a private cache folder owned by the current user without links.")
    return folder


def cached(project, name, *, fetch=True):
    rec = record(project, name)
    digest = rec["sha256"]
    folder = cache_dir(project)
    target = folder / (digest + "." + rec["extension"])
    if (
        target.is_symlink()
        or target.resolve() != target
        or target.exists()
        and not target.is_file()
    ):
        raise ProjectError("Invalid media cache link.")
    if not fetch or project.metadata_only:
        return target
    registry = Registry(project)
    registry.require()
    if target.is_file():
        st = target.stat()
        marker = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if project.verified.get(target) == marker or fingerprint(target) == (
            rec["size_bytes"],
            digest,
        ):
            project.verified[target] = marker
            return target
    import shutil

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < rec["size_bytes"]:
        raise ProjectError(
            "Insufficient cache space. Set CINEYML_SCRATCH to an existing absolute folder on a larger disk."
        )
    errors = []
    for key in registry.targets():
        try:
            with NamedTemporaryFile(dir=target.parent) as tmp:
                call(*registry.split(key), "get", dest=tmp, sha256=digest)
                if fingerprint(Path(tmp.name)) != (rec["size_bytes"], digest):
                    raise ProjectError("Replica failed size or SHA-256 verification.")
                if target.exists():
                    if target.stat().st_nlink != 1:
                        raise ProjectError("Unsafe cache target.")
                    target.unlink()
                try:
                    os.link(tmp.name, target)
                except FileExistsError:
                    if fingerprint(target) != (rec["size_bytes"], digest):
                        raise ProjectError("Conflicting cache entry.") from None
                return target
        except ProjectError as exc:
            errors.append(f"{key} — {exc}")
    raise ProjectError(f"Media {name} unavailable. " + " ".join(errors))


def export(project, name, folder, *, dry_run=False, overwrite=False):
    rec = record(project, name)
    folder = Path(os.path.abspath(Path(folder).expanduser()))
    if folder.resolve() != folder or any(
        folder.is_relative_to(p)
        for p in (
            cache_dir(project),
            project.media,
            project.root / ".git",
            project.root / ".cineyml",
            project.output,
        )
    ):
        raise ProjectError("Choose a separate export directory without links.")
    target = folder / (name + "." + rec["extension"])
    collision = os.path.lexists(target)
    result = dict(id=name, destination=str(target), collision=collision, verified=False, **rec)
    if dry_run:
        return dict(result, status="dry_run")
    if collision and (
        not overwrite
        or target.is_symlink()
        or not target.is_file()
        or target.stat().st_nlink != 1
        or target.is_relative_to(project.root)
    ):
        raise ProjectError(
            "Destination exists. Only a separate regular export can be overwritten with --overwrite."
        )
    if target.is_relative_to(project.root):
        from ..project.git import _ignored

        rel = target.relative_to(project.root)
        if rel not in _ignored(project.root, {str(rel)}):
            raise ProjectError("Choose a Git-ignored destination or a folder outside the project.")
    registry = Registry(project)
    registry.require()
    source = cached(project, name, fetch=False)
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=folder, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            # Write directly beside the destination, even when the cache volume is full.
            errors = []
            for key in [None, *registry.targets()]:
                if key is None and not source.is_file():
                    continue
                try:
                    tmp.seek(0)
                    tmp.truncate()
                    if key is None:
                        import shutil

                        with source.open("rb") as inp:
                            shutil.copyfileobj(inp, tmp, 1024 * 1024)
                    else:
                        call(*registry.split(key), "get", dest=tmp, sha256=rec["sha256"])
                    tmp.flush()
                    if fingerprint(path) == (rec["size_bytes"], rec["sha256"]):
                        break
                    errors.append("Export verification failed.")
                except ProjectError as exc:
                    errors.append(str(exc))
            else:
                raise ProjectError(f"Media {name} unavailable. " + " ".join(errors))
            os.fsync(tmp.fileno())
            if collision:
                os.replace(path, target)
            else:
                os.link(path, target)
            sync_directory(folder)
        finally:
            path.unlink(missing_ok=True)
    return dict(result, status="exported", verified=True)


def publish(project, path):
    if not project.portable:
        return None
    data = describe(path)
    Registry(project).send(path, data)
    return data


def media_fields(obj):
    """Translate portable reference keys in the renderer's private working view only."""
    if isinstance(obj, list):
        for row in obj:
            media_fields(row)
    if not isinstance(obj, dict):
        return
    if isinstance(obj.get("source"), dict) and set(obj["source"]) == {"media"}:
        obj["source"] = obj["source"]["media"]
    if "media" in obj and "kind" not in obj and "type" not in obj:
        if "asset" in obj or "file" in obj:
            raise ProjectError("Choose exactly one media or asset.")
        obj["file"] = obj.pop("media")
    for key, value in obj.items():
        if key not in ("references", "effects"):
            media_fields(value)
