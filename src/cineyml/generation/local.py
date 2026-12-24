"""Run explicit local image and animation jobs in an isolated workspace."""

import json
import os
import re
import shutil
import stat
import struct
import subprocess
import time
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from ..project.data import ProjectError
from .adapters import Reply, Result
from .parameters import values
from .templates import RENDER


def runtime(tool):
    exe = shutil.which(tool)
    if not exe or not Path("/usr/bin/bwrap").is_file() or not shutil.which("ffmpeg"):
        raise ProjectError(f"Local rendering needs {tool}, bubblewrap and FFmpeg.")
    return Path(exe).resolve()


def sandbox(exe, src, out):
    """Expose the runtime and a read-only staging directory. Never bind a project or home."""
    cmd = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "LC_ALL",
        "C.UTF-8",
        "--setenv",
        "PYTHONDONTWRITEBYTECODE",
        "1",
        "--setenv",
        "PYTHONNOUSERSITE",
        "1",
        "--setenv",
        "OMP_NUM_THREADS",
        "1",
        "--setenv",
        "OPENBLAS_NUM_THREADS",
        "1",
    ]

    def mount(path, target):
        if path.exists():
            cmd.extend(["--ro-bind", str(path), target])

    lib = exe.parent.parent / "lib"
    for folder in ("x86_64-linux-gnu", "python3.14", "python3", "locale"):
        mount(Path("/usr/lib") / folder, "/usr/lib/" + folder)
    if lib != Path("/usr/lib"):
        # A privately unpacked Ubuntu installation also has a library directory.
        mount(lib / "x86_64-linux-gnu", "/runtime/lib")
        for path in lib.glob("*.so*"):
            if path.is_file():
                mount(path, "/runtime/" + path.name)
        cmd += ["--setenv", "LD_LIBRARY_PATH", "/runtime/lib:/runtime"]
    for path in Path("/usr/lib").glob("*.so*"):
        if path.is_file():
            mount(path, "/usr/lib/" + path.name)
    if exe.name == "blender":
        mount(lib / "blender", "/usr/lib/blender")
        mount(Path("/usr/share/fonts"), "/usr/share/fonts")
        mount(Path("/etc/fonts"), "/etc/fonts")
    mount(Path("/etc/alternatives"), "/etc/alternatives")
    mount(Path("/etc/ld.so.cache"), "/etc/ld.so.cache")
    mount(exe, "/usr/bin/" + exe.name)
    cmd += [
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib/x86_64-linux-gnu",
        "/lib64",
        "--ro-bind",
        str(src),
        "/input",
        "--bind",
        str(out),
        "/output",
        "--chdir",
        "/input",
        "--remount-ro",
        "/",
        "--",
        "/usr/bin/" + exe.name,
    ]
    return cmd


def invoke(cmd, deadline):
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={"LC_ALL": "C"},
            timeout=max(0.1, deadline - time.monotonic()),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectError("Local renderer unavailable or timed out.") from exc
    if proc.returncode:
        raise ProjectError(
            "Local render failed. Check the program, its resources and bubblewrap support."
        )
    return proc.stdout


def povray(cmd, src, sample, deadline):
    index = sample["frame"]
    declarations = dict(
        **sample["values"],
        CY_Frame=index,
        CY_Time=sample["time"],
        CY_Fps=sample["fps"],
        CY_Take=sample["take"],
    )
    statements = [f"#declare {name} = {value};" for name, value in declarations.items()]
    (src / "frame.pov").write_text(
        "\n".join([*statements, '#include "scene.pov"', ""]), encoding="ascii"
    )
    invoke(
        [
            *cmd,
            "+Iframe.pov",
            f"+O/output/f{index:09d}.png",
            "+FN8",
            "-D",
            "-V",
            "+WT1",
            f"+W{sample['width']}",
            f"+H{sample['height']}",
            f"+K{sample['time']:.12f}",
        ],
        deadline,
    )


def blender(cmd, src, samples, deadline):
    with (src / "params.jsonl").open("w") as stream:
        for sample in samples:
            print(json.dumps(sample, allow_nan=False), file=stream)
    shutil.copyfile(Path(__file__).with_name("blender_driver.py"), src / "driver.py")
    args = ["--background", "--factory-startup", "--disable-autoexec", "--threads", "1"]
    if (src / "model.blend").exists():
        args.append("/input/model.blend")
    invoke([*cmd, *args, "--python-exit-code", "17", "--python", "/input/driver.py"], deadline)


def frames(request, take):
    setup = request["picture"]
    fps = Fraction(setup["fps"])
    for frame in range(setup["first"], setup["first"] + setup["frames"]):
        at = frame / fps
        yield dict(
            frame=frame,
            time=float(at),
            fps=float(fps),
            take=take,
            width=setup["width"],
            height=setup["height"],
            values=values(request["render_parameters"], at),
        )


def collect(folder, setup, video, deadline):
    for frame in range(setup["first"], setup["first"] + setup["frames"]):
        path = folder / f"f{frame:09d}.png"
        if path.is_symlink() or not path.is_file():
            raise ProjectError("Local renderer did not produce regular PNG frames.")
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 1024**3:
            raise ProjectError("Invalid local render output.")
        with path.open("rb") as stream:
            header = stream.read(24)
        if (
            len(header) != 24
            or header[:8] != b"\x89PNG\r\n\x1a\n"
            or struct.unpack(">II", header[16:]) != (setup["width"], setup["height"])
        ):
            raise ProjectError("Unexpected render format or size.")
    if not video:
        return path.read_bytes()
    target = folder.parent / "animation.mp4"
    invoke(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-f",
            "image2",
            "-framerate",
            setup["fps"],
            "-start_number",
            "0",
            "-c:v",
            "png",
            "-i",
            str(folder / "f%09d.png"),
            "-frames:v",
            str(setup["frames"]),
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-movflags",
            "+faststart",
            str(target),
        ],
        deadline,
    )
    return target.read_bytes()


class Local:
    operations = frozenset(RENDER)

    def validate(self, request, *, ready):
        tool = request["program"]["renderer"]
        fmt = "png" if request["operation"] == "image.render" else "mp4"
        if request["output_format"] not in (None, fmt):
            raise ProjectError(f"Use {fmt} for this operation.")
        if ready:
            runtime(tool)
        return dict(renderer=tool, output_format=fmt)

    def submit(self, request, order, inputs):
        program = request["program"]
        tool = program["renderer"]
        exe = runtime(tool)
        deadline = time.monotonic() + 3600
        with TemporaryDirectory(
            prefix="cineyml-local-", dir=os.environ.get("CINEYML_SCRATCH") or None
        ) as work:
            folder = Path(work)
            src, out = folder / "sources", folder / "images"
            src.mkdir()
            out.mkdir()
            for name, doc in program["sources"].items():
                (src / name).write_text(doc["source"], encoding="utf-8")
            for ref, path in zip(request["resolved_inputs"], inputs, strict=True):
                shutil.copyfile(path, src / ref["name"])
            cmd = sandbox(exe, src, out)
            info = invoke([*cmd, "--version"], deadline)
            match = re.search(rb"(?:Blender|POV-Ray)\s+(\d+(?:\.\d+)+)", info)
            if not match:
                raise ProjectError(f"Cannot identify the {tool} version.")
            order["renderer_version"] = match[1].decode()
            order["take"] = len(request["orders"])
            samples = frames(request, order["take"])
            if tool == "povray":
                for sample in samples:
                    povray(cmd, src, sample, deadline)
            else:
                blender(cmd, src, samples, deadline)
            data = collect(
                out, request["picture"], request["operation"] == "video.render", deadline
            )
        return Reply("completed", outputs=[Result("take", data)])

    def status(self, request, order):
        return Reply("failed", error="Local render interrupted.")

    def collect(self, output):
        return output.content
