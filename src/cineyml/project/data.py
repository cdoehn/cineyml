"""YAML 1.2 als Daten lesen und Fehler am zugehörigen Feld melden."""

import math
import os
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.nodes import MappingNode, ScalarNode, SequenceNode


class ProjectError(ValueError):
    """Fachliche Diagnose für das Terminal."""


@dataclass(frozen=True)
class Field:
    value: object
    file: str
    key: str = ""

    def fail(self, reason: str):
        raise ProjectError(f"{self.file} · {self.key or 'Dokument'} — {reason}")

    def __getitem__(self, key: str | int) -> "Field":
        name = f"{self.key}[{key}]" if isinstance(key, int) else f"{self.key}.{key}".lstrip(".")
        return Field(self.value[key], self.file, name)

    def fields(self, required=(), optional=()) -> dict:
        if not isinstance(self.value, dict):
            self.fail("Eine Zuordnung wird erwartet.")
        for name in required:
            if name not in self.value:
                self.fail(f"Pflichtfeld {name} fehlt.")
        for name in self.value:
            if name not in required and name not in optional:
                self[name].fail("Unbekanntes Feld für diese Version.")
        return self.value

    def items(self) -> list["Field"]:
        if not isinstance(self.value, list):
            self.fail("Eine Liste wird erwartet.")
        return [self[index] for index in range(len(self.value))]

    def text(self) -> str:
        if not isinstance(self.value, str) or not self.value.strip() or "\0" in self.value:
            self.fail("Eine nichtleere Zeichenkette wird erwartet.")
        return self.value

    def positive(self, *, integer=False) -> int | float:
        if (
            type(self.value) not in (int, float, Decimal, Fraction)
            or self.value <= 0
            or (integer and not isinstance(self.value, int))
        ):
            self.fail(
                "Eine positive ganze Zahl wird erwartet."
                if integer
                else "Eine positive Zahl wird erwartet."
            )
        return self.value

    def boolean(self) -> bool:
        if type(self.value) is not bool:
            self.fail("Erwartet wird true oder false ohne Anführungszeichen.")
        return self.value


def load_yaml(path: Path, name: str, *, exact: bool = False, text=None) -> Field:
    """Nur Datenknoten verarbeiten. Keine Konstruktoren für fremde Tags aufrufen."""
    yaml = YAML(typ="safe", pure=True)
    yaml.version = (1, 2)
    # Gemeinsame, bereits gelesene Datenknoten wiederverwenden. Rekursion
    # bleibt ein Fehler, da Projektdateien endliche Daten enthalten müssen.
    converted = {}
    visiting = set()

    def convert(node, field: str):
        if node in visiting:
            Field(None, name, field).fail("Zyklischer YAML-Alias.")
        if node not in converted:
            visiting.add(node)
            converted[node] = read(node, field)
            visiting.remove(node)
        return converted[node]

    def read(node, field: str):
        def error(reason):
            Field(None, name, field).fail(f"Zeile {node.start_mark.line + 1} — {reason}")

        tag = node.tag.removeprefix("tag:yaml.org,2002:")
        if isinstance(node, MappingNode) and tag == "map":
            out = {}
            for key, child in node.value:
                if not isinstance(key, ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                    error("Jeder Feldname muss eine Zeichenkette sein.")
                current = f"{field}.{key.value}".lstrip(".")
                if key.value in out:
                    Field(None, name, current).fail(
                        f"Doppelter Schlüssel in Zeile {key.start_mark.line + 1}."
                    )
                out[key.value] = convert(child, current)
            return out
        if isinstance(node, SequenceNode) and tag == "seq":
            return [convert(child, f"{field}[{n}]") for n, child in enumerate(node.value)]
        if isinstance(node, ScalarNode):
            if tag == "timestamp":
                return node.value
            if tag in {"str", "int", "float", "bool", "null"}:
                result = yaml.constructor.construct_object(node, deep=True)
                if isinstance(result, float) and not math.isfinite(result):
                    error("Zahlen müssen endlich sein.")
                if exact and tag == "float":
                    return Decimal(node.value.replace("_", ""))
                return result
        error("Unzulässiger YAML-Typ. Nur Daten sind erlaubt.")

    try:
        if text is None:
            text = path.read_text(encoding="utf-8")
        node = yaml.compose(text)
        if node is None:
            raise ProjectError(f"{name} — Ein YAML-Dokument wird erwartet.")
        if yaml.version != (1, 2):
            raise ProjectError(f"{name} — Nur YAML 1.2 ist zulässig.")
        return Field(convert(node, ""), name)
    except ProjectError:
        raise
    except OSError as exc:
        raise ProjectError(f"{name} — Datei fehlt oder ist nicht lesbar.") from exc
    except (
        YAMLError,
        ValueError,
        KeyError,
        OverflowError,
        TypeError,
        RecursionError,
        IndexError,
    ) as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" · Zeile {mark.line + 1}" if mark else ""
        raise ProjectError(
            f"{name}{where} — Ungültiges YAML. Erwarte ein Dokument in UTF-8."
        ) from exc


def write_yaml(path: Path, data: dict):
    """Erst eine vollständige Datei schreiben, dann den bisherigen Stand ersetzen."""
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.sort_base_mapping_type_on_output = False
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", dir=path.parent, encoding="utf-8", suffix=".tmp", delete=False
        ) as out:
            temporary = Path(out.name)
            yaml.dump(data, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def sync_directory(path: Path):
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
