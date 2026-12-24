"""Only the operator's private configuration can authorize SSH destinations."""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from ..project.data import ProjectError, load_yaml, write_yaml
from . import remote

MISSING = "Configure SSH media storage first. Run cineyml server setup HOST with a trusted host key and a public key or ssh-agent."
DEFAULT = "~/.local/share/cineyml/media"


def check_name(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", value)
        or ".." in value
        or value.endswith(".")
    ):
        raise ProjectError("Invalid name. Use letters, digits, dot, hyphen or underscore.")
    return value


def command(server, volume, action, **params):
    cmd = [
        "ssh",
        "-T",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oConnectTimeout=8",
        "-oServerAliveInterval=30",
        "-oServerAliveCountMax=3",
        "-oClearAllForwardings=yes",
        "-oForwardAgent=no",
    ]
    if server.get("user"):
        cmd += ["-l", check_name(server["user"])]
    if server.get("port"):
        cmd += ["-p", str(int(server["port"]))]
    request = dict(volume=volume, action=action, **params)
    helper = Path(remote.__file__).read_text()
    cmd += [
        check_name(server["host"]),
        shlex.join(["python3", "-I", "-c", helper, json.dumps(request)]),
    ]
    return cmd


def call(server, volume, action, *, source=None, dest=None, **params):
    try:
        result = subprocess.run(
            command(server, volume, action, **params),
            stdin=source or subprocess.DEVNULL,
            stdout=dest or subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=3600,
            check=False,
        )
        if result.returncode:
            error = result.stderr.decode(errors="replace").strip()
            if error.startswith("Storage error:"):
                raise ProjectError(error[:180])
            raise ProjectError(
                f"SSH to {server['host']} failed. Check host key, login, Python 3.12+ and storage permissions."
            )
        return json.loads(result.stdout) if dest is None else {}
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        if isinstance(e, ProjectError):
            raise
        raise ProjectError("SSH transfer failed or returned invalid data.") from e


class Registry:
    def __init__(self, project=None):
        self.path = (
            Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            / "cineyml/config.yml"
        )
        self.data = load_yaml(self.path, "User configuration").value if self.path.is_file() else {}
        if not isinstance(self.data, dict):
            raise ProjectError("Expected a mapping in the private configuration.")
        self.servers = self.data.setdefault("media_servers", {})
        self.sources = self.data.setdefault("media_sources", {})
        self.project = project
        self.policy = self.data
        if project:
            self.policy = self.data.setdefault("media_projects", {}).setdefault(
                project.manifest.value["project"]["id"], {}
            )

    def save(self):
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.path.is_symlink():
            raise ProjectError("Refusing to replace a configuration link.")
        write_yaml(self.path, self.data)

    def server(self, name):
        if name not in self.servers:
            raise ProjectError(f"Unknown server {name}. {MISSING}")
        return self.servers[name]

    def split(self, key):
        name, _, vol = key.partition("/")
        server = self.server(name)
        if vol not in server["volumes"]:
            raise ProjectError(f"Unknown volume {key}.")
        return server, server["volumes"][vol]

    def targets(self, write=False):
        allowed = self.policy.get("attached", list(self.servers))
        keys = [
            s + "/" + v
            for s in self.servers
            if s in allowed
            for v, opt in self.servers[s]["volumes"].items()
            if not (write and opt.get("read_only"))
        ]
        field = "media_write_order" if write else "media_search_order"
        order = self.policy.get(field, self.data.get(field, []))
        return list(dict.fromkeys(k for k in order + keys if k in keys))

    def require(self):
        if not self.targets(True):
            raise ProjectError(MISSING)

    def setup(self, name, user=None, port=None):
        check_name(name)
        server = self.servers.setdefault(name, {"host": name, "volumes": {}})
        if port is not None and not 1 <= port <= 65535:
            raise ProjectError("Invalid SSH port.")
        if user:
            server["user"] = check_name(user)
        if port:
            server["port"] = port
        return self.add(name, "home", DEFAULT, home=True)

    def add(self, name, alias, root, **opt):
        server = self.server(name)
        spec = {"root": root, **opt}
        key = name + "/" + check_name(alias)
        old = server["volumes"].get(alias)
        if not old and any(v["root"] == root for v in server["volumes"].values()):
            raise ProjectError("Directory already registered.")
        if old:
            if old["root"] != root:
                raise ProjectError("Volume already registered at a different location.")
            spec = old
        result = call(server, spec, "setup")
        if any(k != alias and v["id"] == result["id"] for k, v in server["volumes"].items()):
            raise ProjectError("Duplicate volume identity.")
        server["volumes"][alias] = {**spec, "id": result["id"]}
        self.save()
        return dict(volume=key, **result)

    def status(self, keys):
        result = {}
        pools = set()
        for key in keys:
            try:
                data = call(*self.split(key), "status")
                pool = (key.split("/")[0], data["device"])
                data["unique_free_bytes"] = data["free_bytes"] if pool not in pools else 0
                pools.add(pool)
                result[key] = data
            except ProjectError as exc:
                result[key] = {"error": str(exc)}
        return result

    def destinations(self, *, only=None, prefer=None):
        self.require()
        keys = self.targets(True)
        if only:
            keys = [k for k in keys if k == only or k.startswith(only + "/")]
        if prefer:
            if prefer not in keys:
                raise ProjectError("Preferred volume is unavailable or not authorized.")
            keys.remove(prefer)
            keys.insert(0, prefer)
        return keys

    def send(self, path, record, *, only=None, prefer=None):
        keys = self.destinations(only=only, prefer=prefer)
        errors = []
        digest = record["sha256"]
        for key in keys:
            server, volume = self.split(key)
            try:
                status = call(server, volume, "status")
                if status["id"] != volume["id"]:
                    raise ProjectError("Volume identity changed.")
                available = max(0, status["free_bytes"] - volume.get("reserve_bytes", 0))
                if not status["writable"] or available < record["size_bytes"]:
                    try:
                        result = call(server, volume, "verify", sha256=digest)
                    except ProjectError as exc:
                        raise ProjectError(
                            f"No writable space for {record['size_bytes']} bytes. "
                            f"Available after reserve: {available} bytes."
                        ) from exc
                else:
                    with path.open("rb") as stream:
                        result = call(
                            server,
                            volume,
                            "put",
                            source=stream,
                            sha256=digest,
                            size_bytes=record["size_bytes"],
                        )
                if result.get("sha256") == digest:
                    return key
            except ProjectError as exc:
                errors.append(f"{key} — {exc}")
        raise ProjectError(
            "No verified destination. "
            + " ".join(errors)
            + " Run cineyml server status or add a volume with cineyml volume add."
        )
