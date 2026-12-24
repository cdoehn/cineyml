"""CLI diagnostics and machine-readable reports."""

import json
from dataclasses import asdict

from .runtime import Environment

_TOOL_ERRORS = {
    "missing": "not found in PATH",
    "timeout": "timed out after 5 seconds",
    "failed": "failed to query version",
}


def environment_report(environment: Environment, *, as_json: bool) -> str:
    if as_json:
        return json.dumps({"ok": environment.ok, **asdict(environment)}, ensure_ascii=False)

    lines = [f"Python    {environment.python}"]
    for name in ("ffmpeg", "ffprobe"):
        tool = getattr(environment, name)
        lines.append(f"{name:<10}{tool.version or _TOOL_ERRORS[tool.status]}")
    if not environment.ok:
        lines.append("Check the Ubuntu ffmpeg package and the directories in PATH.")
    return "\n".join(lines)
