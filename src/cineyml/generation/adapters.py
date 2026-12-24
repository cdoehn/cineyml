"""Gemeinsamer Vertrag für synchrone und asynchrone Medienaufträge."""

import os
import re
from dataclasses import dataclass, field
from typing import Protocol

from ..project.data import ProjectError


@dataclass(frozen=True)
class Result:
    key: str
    content: bytes | str


@dataclass
class Reply:
    state: str
    job_id: str | None = None
    outputs: list[Result] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    error: str | None = None
    element_id: str | None = None


class Adapter(Protocol):
    operations: frozenset[str]

    def validate(self, request: dict, *, ready: bool) -> dict: ...
    def submit(self, request: dict, order: dict, inputs: list[bytes]) -> Reply: ...
    def status(self, request: dict, order: dict) -> Reply: ...
    def collect(self, output: Result) -> bytes: ...


def credential(adapter, account):
    suffix = "TOKEN" if adapter == "kling" else "API_KEY"
    name = f"CINEYML_{adapter.upper()}_{account.upper().replace('-', '_')}_{suffix}"
    secret = os.environ.get(name, "")
    if not secret or not re.fullmatch(r"[!-~]+", secret):
        raise ProjectError(f"Missing or invalid credentials. Set {name}.")
    return secret


def protected(text):
    for name, value in os.environ.items():
        if name.startswith("CINEYML_") and name.endswith(("_TOKEN", "_API_KEY")) and value:
            text = text.replace(value, "[redacted]")
    return text


def identifier(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9_-]{1,160}", value)
        and protected(value) == value
    )


def adapters():
    from .csound import Csound
    from .local import Local
    from .providers import ElevenLabs, Kling

    return {"local": Local(), "csound": Csound(), "kling": Kling(), "elevenlabs": ElevenLabs()}
