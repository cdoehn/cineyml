"""Versionierbare Laufdateien und eine exklusive Schreibsperre je Filmordner."""

import fcntl
import json
import os
import re
from contextlib import contextmanager

from ..project.data import Field, ProjectError, load_yaml, sync_directory, write_yaml
from ..project.paths import resolve
from .adapters import identifier, protected
from .budget import amount, currency

FINAL = {"failed", "partially_completed", "completed"}
OPEN = {"created", "submission_unknown", "submitted", "running"}


def _check_order(order, run):
    if (
        not identifier(order["reference"])
        or order["state"] not in OPEN | FINAL | {"rejected", "collecting"}
        or not isinstance(order["results"], list)
        or any(cid not in run["candidates"] for cid in order["results"])
        or "job_id" in order
        and not identifier(order["job_id"])
    ):
        raise ValueError
    price, usage = order["pricing"], order["usage"]
    if (
        not isinstance(price, dict)
        or price != run["pricing"]
        or not isinstance(usage, dict)
        or ("cost" in usage) != ("currency" in usage)
    ):
        raise ValueError
    if price:
        currency(price["currency"])
    for data in (price, usage):
        for key, value in data.items():
            if key == "currency":
                currency(value)
            else:
                amount(value)


@contextmanager
def locked(project):
    fd = os.open(project.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ProjectError(
                "Im Filmprojekt läuft bereits eine Änderung. Später erneut versuchen."
            ) from None
        yield
    finally:
        os.close(fd)


class Ledger:
    def __init__(self, project):
        self.project = project
        ref = (
            project.file("runs_dir")
            if "runs_dir" in project.manifest.value["files"]
            else Field("generation-runs", "cineyml.yml", "files.runs_dir")
        )
        root = project.root
        self.directory = resolve(root, ref)
        if (
            self.directory == root
            or self.directory != root / ref.text()
            or any(
                self.directory.is_relative_to(folder) or folder.is_relative_to(self.directory)
                for folder in (project.media, project.output)
            )
            or self.directory.exists()
            and not self.directory.is_dir()
        ):
            ref.fail("Eigenen Ordner für Produktionsläufe innerhalb des Projekts angeben.")

    def path(self, run_id):
        if not isinstance(run_id, str) or not re.fullmatch(r"run-[A-Za-z0-9_-]{1,120}", run_id):
            raise ProjectError("Ungültige Lauf-ID.")
        path = self.directory / (run_id + ".yml")
        relative = path.relative_to(self.project.root)
        if (
            resolve(self.project.root, Field(str(relative), "Laufdatei")) != path
            or path.exists()
            and (not path.is_file() or path.stat().st_nlink != 1)
        ):
            raise ProjectError("Laufdatei ist kein eindeutiges Projektziel.")
        self.project.metadata.add(relative)
        return path

    def load(self, run_id):
        path = self.path(run_id)
        if not path.is_file():
            raise ProjectError("Unbekannte Lauf-ID.")
        doc = load_yaml(path, path.name)
        doc.fields(("run",))
        item = doc["run"]
        if not isinstance(item.value, dict):
            item.fail("Ungültige Laufdaten.")
        run = item.value
        try:
            if (
                run["id"] != run_id
                or run["status"] not in FINAL | OPEN
                or run["project_id"] != self.project.manifest.value["project"]["id"]
                or not isinstance(run["orders"], list)
                or not isinstance(run["candidates"], list)
                or not all(identifier(cid) for cid in run["candidates"])
                or not isinstance(run["provider_job_ids"], list)
                or not isinstance(run["results"], list)
                or not isinstance(run["errors"], list)
                or not isinstance(run["created_at"], str)
                or not isinstance(run["operation"], str)
                or not isinstance(run["keep_response"], bool)
                or type(run["requested_candidate_count"]) is not int
                or run["requested_candidate_count"] < 1
                or not isinstance(run["job"], str)
                or not identifier(run["adapter"])
                or (run["adapter"] == "csound") != (run["account"] is None)
                or (
                    run["account"] is not None
                    and not re.fullmatch("[a-z][a-z0-9-]{0,62}", run["account"])
                )
            ):
                raise ValueError
            if run.get("element"):
                if run["operation"] not in ("element.create", "element.delete") or (
                    (run["status"] == "completed" or run["operation"] == "element.delete")
                    and not identifier(run["element_id"])
                ):
                    raise ValueError
            elif not isinstance(run["target_asset"], str):
                raise ValueError
            for order in run["orders"]:
                _check_order(order, run)
        except KeyError, TypeError, ValueError:
            item.fail("Laufdatei passt nicht zum Film oder ist beschädigt.")
        return run

    def all(self):
        if not self.directory.exists():
            return []
        return [
            self.load(p.stem)
            for p in sorted(self.directory.iterdir())
            if p.name.startswith("run-") and p.suffix == ".yml"
        ]

    def save(self, run, *, create=False):
        path = self.path(run["id"])
        if create == path.exists():
            raise ProjectError("Laufdatei fehlt oder Lauf-ID ist bereits belegt.")
        if create:
            self.project.check_git()
            self.directory.mkdir(parents=True, exist_ok=True)
            sync_directory(self.directory.parent)
        raw = json.dumps(run, ensure_ascii=False)
        if raw != protected(raw):
            raise ProjectError("Lauf enthält vertrauliche Daten.")
        write_yaml(path, {"run": run})
