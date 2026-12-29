"""Nur eigene, unveränderte Ausgaben unter demselben Namen ersetzen."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..media import fingerprint
from ..project.data import Field, ProjectError
from ..project.loader import Project
from ..project.paths import resolve
from . import HTML_SUFFIXES


def _check_targets(project: Project, board_layout="auto"):
    outputs = {
        "film": project.film,
        "animatic": project.preview,
        "storyboard": project.film.with_suffix(".storyboard" + HTML_SUFFIXES[board_layout]),
    }
    for kind, path in (("film", project.film), ("animatic", project.preview)):
        for suffix in (".section", ".small", ".section.small"):
            outputs[kind + suffix] = path.with_suffix(suffix + ".mp4")
    if getattr(project, "encode_target", None):
        outputs["alternate"] = project.encode_target
    targets = list(outputs.values())
    targets.extend([path.with_name(f".{path.name}.cineyml.json") for path in targets])
    inputs = [
        project.root / path for path in project.sources | project.metadata | {Path(".gitignore")}
    ]
    for i, path in enumerate(targets):
        relative = path.relative_to(project.root).as_posix()
        actual = resolve(project.root, Field(relative, "cineyml.yml", "render.output"))
        if actual != path or not actual.is_relative_to(project.output):
            raise ProjectError(f"Invalid output target “{relative}”.")
        if path.exists() and not path.is_file():
            raise ProjectError(f"Output target “{relative}” is not a regular file.")
        for source in [*inputs, *targets[:i]]:
            if path == source or (path.exists() and source.exists() and path.samefile(source)):
                raise ProjectError(
                    f"Output target “{relative}” is also an input or a second target."
                )
    return outputs


def _proof(target: Path, receipt: Path, owner: dict):
    if not receipt.exists():
        if target.exists():
            raise ProjectError(f"Existing file “{target.name}” has no output receipt.")
        return None
    try:
        record = json.loads(receipt.read_bytes())
        if (
            not isinstance(record, dict)
            or any(record.get(k) != v for k, v in owner.items())
            or record.get("cut", "main") != owner.get("cut", "main")
            or record.get("variant") != owner.get("variant")
            or record.get("approval") != owner.get("approval")
        ):
            raise ValueError
        if target.exists() and record.get("sha256") != fingerprint(target)[1]:
            raise ValueError
    except (OSError, ValueError, RecursionError) as exc:
        raise ProjectError(f"Unrecognized or modified output “{target.name}”.") from exc
    return record


def _owner(project, kind, target):
    owner = {
        "project_id": project.manifest.value["project"]["id"],
        "kind": kind,
        "target": target.relative_to(project.root).as_posix(),
    }
    if project.cut_id != "main":
        owner["cut"] = project.cut_id
    if project.variant:
        owner["variant"] = project.variant
    if project.frozen:
        owner["approval"] = project.frozen["digest"]
    return owner


def inspect_output(project: Project, kind: str):
    """Verify a full render against its local receipt before or after transfer."""
    proof, _ = verified_output(project, kind)
    return proof


def verified_output(project: Project, kind: str):
    """Return the index from the same verified receipt as the output hash."""
    target = _check_targets(project)[kind]
    if not target.is_file() or not target.stat().st_size:
        raise ProjectError(f"Missing or empty output “{target.name}”.")
    receipt = target.with_name(f".{target.name}.cineyml.json")
    owner = _owner(project, kind, target)
    record = _proof(target, receipt, owner)
    if record is None:
        raise ProjectError("No matching render receipt.")
    from .review_data import binding

    editorial = binding(record)
    size, digest = fingerprint(receipt)
    proof = {
        "verified": True,
        "edit_fingerprint": editorial["fingerprint"] if editorial else None,
        **owner,
        "cut": project.cut_id,
        "files": [
            dict(path=owner["target"], size_bytes=target.stat().st_size, sha256=record["sha256"]),
            dict(path=receipt.relative_to(project.root).as_posix(), size_bytes=size, sha256=digest),
        ],
    }
    return proof, editorial


@contextmanager
def destination(project: Project, *, kind: str, report: dict, board_layout="auto"):
    """Erst nach erfolgreicher Prüfung des temporären Films das Ziel austauschen."""
    targets = _check_targets(project, board_layout)
    target = targets[kind]
    receipt = target.with_name(f".{target.name}.cineyml.json")
    log = target.with_name(f"{target.name}.render-{uuid4().hex}.json")
    owner = _owner(project, kind, target)
    previous = _proof(target, receipt, owner)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".cineyml-") as directory:
        folder = Path(directory)
        temporary = folder / ("board.html" if kind == "storyboard" else "film.mp4")
        yield temporary, target
        size, digest = fingerprint(temporary)
        report.update(size_bytes=size)
        if not size:
            raise ProjectError("Empty film output.")
        if (
            _check_targets(project, board_layout) != targets
            or _proof(target, receipt, owner) != previous
        ):
            raise ProjectError("Output target changed during rendering.")
        if project.portable and kind != "storyboard":
            from ..storage.objects import publish

            try:
                report["stored"] = publish(project, temporary)
            except ProjectError as exc:
                pending = project.output / ("pending-" + digest + ".mp4")
                if not pending.exists():
                    os.link(temporary, pending)
                raise ProjectError(
                    f"Publication pending. Retry cineyml media publish {pending.relative_to(project.root)}."
                ) from exc
        new = folder / "proof.json"
        old = folder / "previous.json"
        from .review_data import receipt as binding

        new.write_text(
            json.dumps(
                {**owner, "sha256": digest, **binding(report.get("editorial"), digest)},
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        if previous is not None:
            os.link(receipt, old)
        details = folder / "report.json"
        details.write_text(
            json.dumps({**owner, **report, "sha256": digest}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.link(details, log)
        exchanged = False
        try:
            os.replace(new, receipt)
            exchanged = True
            os.replace(temporary, target)
        except BaseException:
            log.unlink(missing_ok=True)
            if exchanged:
                if old.exists():
                    os.replace(old, receipt)
                else:
                    receipt.unlink()
            raise
