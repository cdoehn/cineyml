"""Relay a provider response to SSH. No provider credentials or URL cross that channel."""

import hashlib
import json
import subprocess

from ..generation import transport
from ..media import _inspect
from ..project.data import ProjectError
from .connection import call, command
from .objects import description


class _StorageError(RuntimeError):
    """Disk or SSH failure. A different target may accept a fresh download."""


class _Writer:
    def __init__(self, stream):
        self.stream = stream
        self.sha = hashlib.sha256()
        self.header = bytearray()
        self.size = 0

    def write(self, data):
        if not data:
            return 0
        self.header.extend(data[: 256 - len(self.header)])
        self.size += len(data)
        self.sha.update(data)
        try:
            for i in range(0, len(data), 1024 * 1024):
                block = data[i : i + 1024 * 1024]
                self.stream.write(len(block).to_bytes(4, "big"))
                self.stream.write(block)
        except OSError as exc:
            raise _StorageError from exc
        return len(data)


def _put(server, volume, download, expected):
    with subprocess.Popen(
        command(server, volume, "receive"),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        writer = _Writer(proc.stdin)
        try:
            download(writer)
            digest = writer.sha.hexdigest()
            if expected and digest != expected:
                raise ProjectError("Result identity changed. Existing media was retained.")
            # A socket EOF is never a successful transfer. Only this record permits publication.
            proc.stdin.write(bytes(4) + writer.sha.digest())
            output, _ = proc.communicate(timeout=90)
            if proc.returncode:
                raise _StorageError
        finally:
            if proc.poll() is None:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
    try:
        receipt = json.loads(output)
        if receipt["sha256"] != digest or receipt["size_bytes"] != writer.size:
            raise _StorageError
        return _inspect(receipt["metadata"], writer.header), writer.size, digest
    except (ValueError, TypeError, KeyError, OverflowError, ZeroDivisionError) as exc:
        raise _StorageError from exc


def relay(reg, options, mid, expected, download):
    """Return None only for a plain Python server without the optional media probe."""
    errors = []
    for key in reg.destinations(**options):
        server, volume = reg.split(key)
        try:
            status = call(server, volume, "status")
        except ProjectError:
            errors.append(key)
            continue
        if (
            status["id"] != volume["id"]
            or not status["writable"]
            or status["free_bytes"] <= volume.get("reserve_bytes", 0)
        ):
            errors.append(key)
            continue
        if not status.get("stream_probe"):
            return None
        try:
            info, size, digest = _put(server, volume, download, expected)
        except transport.TransportError:
            raise
        except OSError, subprocess.TimeoutExpired, _StorageError:
            errors.append(key)
            continue
        return description(info, size, digest, mid), info, key
    raise ProjectError(
        "No verified streaming destination. Check free space, SSH and ffprobe on "
        + (", ".join(errors) or "the selected volume")
        + "."
    )
