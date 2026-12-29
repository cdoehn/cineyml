"""Private per-project FFprobe facts. Never store decisions, paths or source tags."""

import contextlib
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from .commands import emit, group, leaf
from .project.data import ProjectError
from .project.paths import find_root

SCHEMA = 1
LIMIT = 64 * 1024**2
ENTRY = re.compile(r"[0-9a-f]{64}-[0-9a-f]{64}\.json")
_current = None


def token(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()
    ).hexdigest()


def folder(root):
    base = Path(
        os.environ.get("CINEYML_SCRATCH")
        or os.environ.get("XDG_CACHE_HOME")
        or Path.home() / ".cache"
    )
    if not base.is_absolute() or base.resolve() != base or base.is_relative_to(root):
        raise OSError("Unsafe analysis directory")
    if os.environ.get("CINEYML_SCRATCH") and not base.is_dir():
        raise OSError("No scratch space")
    path = base / ("cineyml-analysis-" + token(str(root))[:24])
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    s = path.lstat()
    if (
        not stat.S_ISDIR(s.st_mode)
        or s.st_mode & 0o077
        or s.st_uid != os.getuid()
        or not s.st_mode & 0o200
    ):
        raise OSError("Private directory required")
    return path


def inventory(path):
    if path is None:
        return []
    entries = []
    for f in path.iterdir():
        if ENTRY.fullmatch(f.name):
            try:
                s = f.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and s.st_nlink == 1:
                entries.append((s.st_mtime_ns, f, s.st_size))
    return sorted(entries)


@contextlib.contextmanager
def locked(path):
    if path is None:
        yield
        return
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def trim(path, limit, media=None, dry=False):
    items = inventory(path)
    size = remaining = sum(i[2] for i in items)
    count = 0
    for _, f, n in items:
        if remaining <= limit:
            break
        if media and not f.name.startswith(media + "-"):
            continue
        if not dry:
            f.unlink(missing_ok=True)
        remaining -= n
        count += 1
    return dict(
        schema=SCHEMA,
        entries=len(items),
        bytes=size,
        removed=count,
        remaining_bytes=remaining,
        dry_run=dry,
    )


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


class Cache:
    def __init__(self, root, mode="auto"):
        self.mode = mode
        self.path = None
        self.memory = {}
        self.digests = {}
        self.stats = defaultdict(Counter)
        self.keys = defaultdict(set)
        self.lock = threading.RLock()
        self.start = time.monotonic()
        self.warnings = []
        self.tool = None
        if mode != "off":
            try:
                self.path = folder(root)
            except OSError, RuntimeError:
                self.disable()

    def disable(self):
        self.path = None
        if not self.warnings:
            self.warnings.append("Analysis cache unavailable. Using in-memory measurements only.")
            print("Warning – " + self.warnings[0], file=sys.stderr)

    def report(self):
        try:
            usage = inventory(self.path)
        except OSError:
            self.disable()
            usage = []
        return dict(
            schema=SCHEMA,
            mode=self.mode,
            bytes=sum(i[2] for i in usage),
            entries=len(usage),
            elapsed_ms=round(1000 * (time.monotonic() - self.start), 3),
            warnings=self.warnings,
            operations={k: dict(**v, unique=len(self.keys[k])) for k, v in self.stats.items()},
        )

    def identity(self, stream):
        s = stamp(os.fstat(stream.fileno()))
        if s not in self.digests:
            stream.seek(0)
            self.digests[s] = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        return s, self.digests[s]

    def build(self):
        name = shutil.which("ffprobe")
        if not name:
            raise ProjectError("Missing ffprobe.")
        exe = Path(name)
        s = stamp(exe.stat())
        if self.tool is None or self.tool[0] != s:
            with exe.open("rb") as stream:
                self.tool = s, hashlib.file_digest(stream, "sha256").hexdigest()
        return self.tool

    def request(self, stream, op, options, call):
        with self.lock:
            before, digest = self.identity(stream)
            counts = self.stats[op]
            for k in (
                "requests",
                "memory_hits",
                "persistent_hits",
                "misses",
                "launches",
                "invalid",
                "refresh",
                "elapsed_ms",
            ):
                counts[k] += 0
            counts["requests"] += 1
            key = digest + "-" + token([SCHEMA, self.build(), op, options]) + ".json"
            self.keys[op].add(key)
            if key in self.memory:
                counts["memory_hits"] += 1
                return self.memory[key]

            started = False

            def run():
                nonlocal started
                started = True
                counts["misses"] += 1
                counts["launches"] += 1
                start = time.monotonic()
                try:
                    value = call()
                finally:
                    counts["elapsed_ms"] += round((time.monotonic() - start) * 1000, 3)
                if stamp(os.fstat(stream.fileno())) != before:
                    raise ProjectError("Source changed during analysis. Retry the command.")
                if value is not None:
                    self.memory[key] = value
                return value

            if self.path is None:
                return run()
            f = self.path / key
            try:
                with locked(self.path):
                    if self.mode == "refresh":
                        counts["refresh"] += 1
                    elif f.exists() or f.is_symlink():
                        try:
                            info = f.lstat()
                            if (
                                not stat.S_ISREG(info.st_mode)
                                or info.st_nlink != 1
                                or info.st_size > 1024 * 1024
                            ):
                                raise ValueError
                            record = json.loads(f.read_bytes())
                            if record["checksum"] != token([key, record["value"]]):
                                raise ValueError
                            self.memory[key] = record["value"]
                            counts["persistent_hits"] += 1
                            return record["value"]
                        except ValueError, TypeError, KeyError, RecursionError:
                            counts["invalid"] += 1
                            f.unlink()
                    else:
                        counts["new_key"] += 1
                    value = run()
                    if value is None:
                        return value
                    payload = json.dumps(
                        dict(value=value, checksum=token([key, value])), allow_nan=False
                    ).encode()
                    if len(payload) <= 1024 * 1024:
                        with NamedTemporaryFile(dir=self.path, delete_on_close=False) as tmp:
                            tmp.write(payload)
                            tmp.flush()
                            os.replace(tmp.name, f)
                        trim(self.path, LIMIT)
                    return value
            except OSError:
                self.disable()
                if key in self.memory:
                    return self.memory[key]
                if started:
                    raise
                return run()


def measure(stream, operation, options, call):
    if _current is None:
        return call()
    return _current.request(stream, operation, options, call)


@contextlib.contextmanager
def session(cache):
    global _current
    previous = _current
    _current = cache
    try:
        yield cache
    finally:
        _current = previous


def invoke(args):
    if not hasattr(args, "analysis_cache"):
        return args.handler(args)
    mode = (
        "refresh"
        if getattr(args, "refresh", False) and args.analysis_cache != "off"
        else args.analysis_cache
    )
    cache = Cache(find_root(args.project), mode)
    use_json = args.cache_stats and getattr(args, "json", False)
    buffer = io.StringIO()
    with (
        session(cache),
        contextlib.redirect_stdout(buffer) if use_json else contextlib.nullcontext(),
    ):
        code = args.handler(args)
    if args.cache_stats:
        report = cache.report()
        if use_json:
            lines = buffer.getvalue()
            try:
                result = json.loads(lines)
            except ValueError:
                result = [json.loads(line) for line in lines.splitlines() if line.strip()]
            print(json.dumps(dict(result=result, analysis_cache=report)))
        else:
            print(json.dumps(report), file=sys.stderr)
    return code


def manage(args):
    root = find_root(args.project)
    path = folder(root)
    media = None
    if getattr(args, "media", None):
        from .assets import Catalog
        from .project.loader import open_project

        project = open_project(args.project)
        project.metadata_only = True
        Catalog(project)
        if not project.dictionary or args.media not in project.dictionary:
            raise ProjectError("Unknown media ID.")
        media = project.dictionary[args.media]["sha256"]
    limit = 0
    if args.operation.endswith("stats"):
        limit = sys.maxsize
    if args.operation.endswith("prune"):
        match = re.fullmatch(r"(\d+)(B|KiB|MiB|GiB)?", args.max_size)
        if not match or len(match[1]) > 20:
            raise ProjectError("Use bytes or an integer with KiB, MiB or GiB.")
        limit = int(match[1]) * 1024 ** [None, "KiB", "MiB", "GiB"].index(
            None if match[2] == "B" else match[2]
        )
    with locked(path):
        return emit(args, trim(path, limit, media, getattr(args, "dry_run", False)))


def register(commands, parser):
    from .help import children, pages

    a = group(
        group(commands, "cache", "Maintain disposable project caches."),
        "analysis",
        "Inspect or remove measured facts for this project.",
    )
    dry = ("--dry-run", "List counts without deleting any entries.")
    leaf(a, "stats", "Show private entry count and bytes.", "--json", manage)
    leaf(
        a,
        "clear",
        "Delete analysis entries only.",
        "--media take --dry-run",
        manage,
        options=[
            ("--media ID", "Limit removal to one media digest, including aliases. Default all."),
            dry,
        ],
    )
    leaf(
        a,
        "prune",
        "Remove oldest entries down to a byte limit.",
        "--max-size 16MiB --dry-run",
        manage,
        options=[
            ("--max-size SIZE", "Target in bytes, KiB, MiB or GiB.", dict(required=True)),
            dry,
        ],
    )
    for page in pages(parser):
        if children(page) or page.prog.split()[-1] == "cineyml":
            continue
        if page.prog.split()[1] not in (
            "validate",
            "render",
            "inspect",
            "check",
            "review",
            "storyboard",
            "concept",
            "variant",
            "sheet",
            "cut",
            "deliver",
        ):
            continue
        if page.prog == "cineyml validate":
            page.options.add_argument(
                "--json",
                action="store_true",
                help="Report validated scene and shot counts in JSON.",
            )
            page.syntax += " [--json]"
        page.options.add_argument(
            "--analysis-cache",
            choices=["auto", "off", "refresh"],
            metavar="MODE",
            default="auto",
            help="Reuse verified facts (auto), renew them (refresh) or bypass disk (off).",
        )
        page.options.add_argument(
            "--cache-stats",
            action="store_true",
            help="Print probe counts to stderr or wrap JSON in result and analysis_cache.",
        )
        page.syntax += " [--analysis-cache MODE] [--cache-stats]"
