"""Small standard-library helper sent over a verified SSH channel. No installed daemon."""

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import uuid
from pathlib import Path


def require(test, message):
    if not test:
        raise ValueError(message)


def descend(path, create=False, device=None):
    for part in path.parts:
        require(part not in ("..", "/"), "Unsafe volume path.")
        if create:
            try:
                os.mkdir(part, 0o700)
            except FileExistsError:
                pass
        fd = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW)
        os.fchdir(fd)
        os.close(fd)
        if device is not None:
            require(os.stat(".").st_dev == device, "Unexpected nested mount.")


def regular(path):
    require(stat.S_ISREG(os.lstat(path).st_mode), "Expected a regular file.")
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def checksum(path):
    with regular(path) as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def receive(volume, device):
    """The sender must finish every length-delimited record and confirm the digest."""
    import subprocess

    data = sys.stdin.buffer
    name = ".part-" + uuid.uuid4().hex
    reserve = volume.get("reserve_bytes", 0)
    identity = hashlib.sha256()
    size = 0
    with open(name, "x+b") as output:
        root = os.open(".", os.O_DIRECTORY)
        try:
            while True:
                field = data.read(4)
                require(len(field) == 4, "Interrupted stream.")
                count = int.from_bytes(field, "big")
                if count == 0:
                    break
                require(count <= 1024 * 1024, "Oversized block.")
                chunk = data.read(count)
                require(len(chunk) == count, "Interrupted stream.")
                size += count
                require(shutil.disk_usage(".").free >= count + reserve, "Insufficient space.")
                output.write(chunk)
                identity.update(chunk)
            require(size > 0 and data.read(32) == identity.digest(), "Incomplete stream.")
            output.flush()
            os.fsync(output.fileno())
            key = identity.hexdigest()
            require(checksum(name) == key, "Stored digest mismatch.")
            output.seek(0)
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "fd",
                    "-read_intervals",
                    "%+#64",
                    "-show_entries",
                    "stream=codec_type,codec_name,duration,duration_ts,time_base,nb_frames,width,height,sample_rate,channels,avg_frame_rate:"
                    "stream_disposition=attached_pic:format=format_name,duration:format_tags=major_brand:frame=media_type",
                    "-of",
                    "json",
                    "-i",
                    "fd:",
                ],
                stdin=output,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=False,
            )
            require(result.returncode == 0, "Invalid incoming media.")
            metadata = json.loads(result.stdout)
            require(metadata.get("frames"), "No decoded media.")
            descend(Path("objects/sha256") / key[:2] / key[2:4], True, device)
            try:
                os.link(name, key, src_dir_fd=root)
            except FileExistsError:
                require(checksum(key) == key, "Replica conflict.")
            directory = os.open(".", os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            return dict(sha256=key, size_bytes=size, metadata=metadata)
        finally:
            os.unlink(name, dir_fd=root)
            os.close(root)


def run(request):
    os.umask(0o077)
    volume = request["volume"]
    action = request["action"]
    root = Path(volume["root"]).expanduser()
    mount = Path(volume.get("mount") or "/")
    require(
        root.is_absolute() and root != Path("/") and root.is_relative_to(mount), "Invalid root."
    )
    require(mount.is_mount() and mount.resolve() == mount, "Expected mount is missing.")
    os.chdir(mount)
    require(Path.cwd() == mount and Path(".").absolute().is_mount(), "Mount changed.")
    read_only = volume.get("read_only", False)
    setup = action == "setup"
    if volume.get("mount"):
        require(root != mount or not setup or root.is_dir(), "Missing mount.")
    descend(root.relative_to(mount), setup and not read_only and not volume.get("id"))
    require(Path.cwd() == root, "Volume moved.")
    st = os.stat(".")
    # Keep temporary writes relative to the already opened directory even if the mount disappears.

    marker = Path(".cineyml-volume")
    if setup and not read_only and not volume.get("id") and not marker.exists():
        require(
            not any(Path(p).exists() for p in ("objects", ".incoming")),
            "Unmanaged object directory.",
        )
        if volume.get("home"):
            require(not any(root.iterdir()), "Default directory already contains unrelated data.")
        with marker.open("x") as stream:
            stream.write(str(uuid.uuid4()))
    if read_only and not marker.exists():
        identity = f"archive-{st.st_dev}-{st.st_ino}"
    else:
        with regular(marker) as stream:
            identity = str(uuid.UUID(stream.read(64).decode()))
    require(identity == volume.get("id", identity), "Volume identity changed.")
    free = shutil.disk_usage(".").free
    if action in ("setup", "status"):
        if setup and not read_only:
            for name in ("inbox", "objects"):
                Path(name).mkdir(exist_ok=True)
                require(not Path(name).is_symlink() and Path(name).is_dir(), "Unsafe directory.")
            with tempfile.TemporaryFile(dir="."):
                pass
        return dict(
            id=identity,
            free_bytes=free,
            stream_probe=bool(shutil.which("ffprobe")),
            device=st.st_dev,
            writable=not read_only and os.access(".", os.W_OK),
        )
    if action == "receive":
        require(not read_only, "Read-only volume.")
        return receive(volume, st.st_dev)
    if action == "scan":
        rows = []
        for folder, dirs, files in Path(".").walk():
            dirs[:] = sorted(
                p
                for p in dirs
                if not p.startswith(".")
                and p != "objects"
                and not (folder / p).is_symlink()
                and (folder / p).stat().st_dev == st.st_dev
            )
            for name in sorted(files):
                p = folder / name
                if name.startswith(".") or p.is_symlink() or not p.is_file():
                    continue
                rows.append(dict(name=str(p), size_bytes=p.stat().st_size))
                require(len(rows) <= 100000, "Scan too large. Register a smaller directory.")
        return dict(entries=rows)
    if action == "read":
        p = Path(request["path"])
        require(
            p.parts and not p.is_absolute() and not any(s.startswith(".") for s in p.parts),
            "Invalid source.",
        )
        descend(p.parent, device=st.st_dev)
        with regular(p.name) as src:
            shutil.copyfileobj(src, sys.stdout.buffer, 1024 * 1024)
        return None
    key = request["sha256"]
    require(re.fullmatch("[0-9a-f]{64}", key), "Invalid digest.")
    writing = action == "put"
    require(not writing or not read_only, "Read-only volume.")
    descend(Path("objects/sha256") / key[:2] / key[2:4], writing, st.st_dev)
    if action == "get":
        with regular(key) as src:
            shutil.copyfileobj(src, sys.stdout.buffer, 1024 * 1024)
        return None
    if os.path.lexists(key):
        require(checksum(key) == key, "Corrupt replica.")
        return dict(sha256=key, existing=True)
    require(writing, "Object unavailable.")
    require(
        free >= request["size_bytes"] + volume.get("reserve_bytes", 0), "Insufficient free space."
    )
    name = ".part-" + uuid.uuid4().hex
    with open(name, "xb") as stream:
        try:
            remaining = request["size_bytes"]
            sha = hashlib.sha256()
            while remaining:
                chunk = sys.stdin.buffer.read(min(1024 * 1024, remaining))
                require(chunk, "Transfer interrupted.")
                sha.update(chunk)
                stream.write(chunk)
                remaining -= len(chunk)
            stream.flush()
            os.fsync(stream.fileno())
            require(sha.hexdigest() == key and checksum(stream.name) == key, "Digest mismatch.")
            try:
                os.link(stream.name, key)
            except FileExistsError:
                require(checksum(key) == key, "Replica conflict.")
            fd = os.open(".", os.O_DIRECTORY)
            os.fsync(fd)
            os.close(fd)
        finally:
            os.unlink(stream.name)
    return dict(sha256=key, existing=False)


if __name__ == "__main__":
    try:
        result = run(json.loads(sys.argv[1]))
        if result is not None:
            print(json.dumps(result))
    except (OSError, ValueError, KeyError) as error:
        print(
            "Storage error:",
            error.strerror if isinstance(error, OSError) else str(error),
            file=sys.stderr,
        )
        sys.exit(1)
