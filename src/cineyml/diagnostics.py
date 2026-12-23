"""Deutsche Meldungen und maschinenlesbare Ausgaben der Kommandozeile."""

import json
from dataclasses import asdict

from .runtime import Environment

_TOOL_ERRORS = {
    "missing": "nicht im PATH gefunden",
    "timeout": "Zeitlimit von 5 Sekunden überschritten",
    "failed": "Versionsabfrage fehlgeschlagen",
}


def environment_report(environment: Environment, *, as_json: bool) -> str:
    if as_json:
        return json.dumps({"ok": environment.ok, **asdict(environment)}, ensure_ascii=False)

    lines = [f"Python    {environment.python}"]
    for name in ("ffmpeg", "ffprobe"):
        tool = getattr(environment, name)
        lines.append(f"{name:<10}{tool.version or _TOOL_ERRORS[tool.status]}")
    if not environment.ok:
        lines.append("Prüfe das Ubuntu-Paket ffmpeg und die Verzeichnisse im PATH.")
    return "\n".join(lines)
