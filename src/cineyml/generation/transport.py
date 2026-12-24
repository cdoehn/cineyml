"""HTTPS ohne Weiterleitungen, fremde Zugangsdaten oder unbereinigte Fehlertexte."""

import json
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from ..project.data import ProjectError
from .adapters import credential

HOSTS = {"kling": "api-singapore.klingai.com", "elevenlabs": "api.elevenlabs.io"}
MAX_MEDIA = 512 * 1024 * 1024


class TransportError(ProjectError):
    def __init__(self, code):
        self.code = code
        super().__init__(
            {
                "rate_limit": "Rate limit reached.",
                "denied": "Request rejected.",
                "transfer": "Incomplete or invalid transfer.",
            }.get(code, "Provider network error.")
        )


def _send(host, path, data, headers, limit, dest=None):
    connection = HTTPSConnection(host, timeout=90)
    try:
        connection.request("POST" if data is not None else "GET", path, body=data, headers=headers)
        response = connection.getresponse()
        if response.status == 429:
            raise TransportError("rate_limit")
        if response.status in (400, 401, 403, 404, 405, 413, 415, 422):
            raise TransportError("denied")
        if response.status != 200:
            raise TransportError("network")
        length = response.getheader("Content-Length")
        if length is not None and not 0 < int(length) <= limit:
            raise TransportError("transfer")
        if dest is not None:
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > limit:
                    raise TransportError("transfer")
                dest.write(chunk)
            if total == 0 or length is not None and total != int(length):
                raise TransportError("transfer")
            return None, response.headers
        content = response.read(limit + 1)
        if (
            not content
            or len(content) > limit
            or length is not None
            and len(content) != int(length)
        ):
            raise TransportError("transfer")
        return content, response.headers
    except TransportError:
        raise
    except HTTPException, OSError, ValueError, UnicodeError, OverflowError:
        raise TransportError("network") from None
    finally:
        connection.close()


def api(adapter, account, path, payload=None):
    token = credential(adapter, account)
    headers = {"Authorization": "Bearer " + token} if adapter == "kling" else {"xi-api-key": token}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    return _send(
        HOSTS[adapter],
        path,
        data,
        headers,
        MAX_MEDIA if adapter == "elevenlabs" else 4 * 1024 * 1024,
    )


def download(url, *, dest=None):
    if not isinstance(url, str) or not url.isascii():
        raise TransportError("transfer")
    try:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.port not in (None, 443)
            or parts.username is not None
            or not parts.hostname.endswith(
                (".klingai.com", ".kling.ai", ".kwimgs.com", ".klingai.net", ".kechuangai.com")
            )
        ):
            raise TransportError("transfer")
    except ValueError:
        raise TransportError("transfer") from None
    target = parts.path + ("?" + parts.query if parts.query else "")
    content, headers = _send(parts.hostname, target, None, {}, MAX_MEDIA, *([dest] if dest else []))
    if (
        not headers.get("Content-Type", "")
        .lower()
        .startswith(("image/", "video/", "audio/", "application/octet-stream"))
    ):
        raise TransportError("transfer")
    return content
