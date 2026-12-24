"""Portable source declarations for local image and animation jobs."""

import hashlib
import re
from fractions import Fraction
from pathlib import Path

from ..project.paths import resolve
from ..storage.objects import record
from .parameters import controls, schema

RENDER = {"image.render": {"image"}, "video.render": {"video"}}


def _source(project, field, suffix):
    path = resolve(project.root, field)
    relative = path.relative_to(project.root)
    if (
        path.suffix != suffix
        or not path.is_file()
        or path.stat().st_nlink != 1
        or path.is_relative_to(project.output)
        or path.is_relative_to(project.media)
        or path != project.root / field.text()
        or any(p.startswith(".") or p.lower() in ("credentials", "secrets") for p in relative.parts)
        or path.stat().st_size > 4 * 1024**2
    ):
        field.fail(f"Use a regular UTF-8 {suffix} source inside the project, up to 4 MiB.")
    raw = path.read_bytes()
    try:
        text = raw.decode()
    except UnicodeError:
        field.fail("Expected UTF-8 generator code.")
    if not text.strip() or "\0" in text:
        field.fail("Expected nonempty text without NUL.")
    project.metadata.add(relative)
    return dict(path=relative.as_posix(), sha256=hashlib.sha256(raw).hexdigest(), source=text)


def template(project, program):
    if not project.portable:
        program.fail("Migrate the film to format 2.0 for local picture jobs.")
    data = program.fields(("renderer",), ("file", "model", "resources", "includes", "controls"))
    renderer = program["renderer"].text()
    if renderer not in ("povray", "blender"):
        program.fail("Choose blender or povray.")
    if renderer == "povray" and ("model" in data or "file" not in data):
        program.fail("POV-Ray needs a .pov file. Use includes for additional scene code.")
    if not ("model" in data or "file" in data):
        program.fail("Provide a model media ID or an external Blender script.")
    schema(program)
    docs = {}
    resources = {}
    if "file" in data:
        extension = ".pov" if renderer == "povray" else ".py"
        docs["scene" + extension] = _source(project, program["file"], extension)
    if "model" in data:
        mid = program["model"].text()
        row = record(project, mid)
        if row["extension"] != "blend" or row["kind"] != "file":
            program["model"].fail("Expected a .blend model imported by its media ID.")
        resources["model.blend"] = dict(media=mid, sha256=row["sha256"])
    for kind in ("resources", "includes"):
        if kind not in data:
            continue
        if not isinstance(data[kind], dict):
            program[kind].fail("Map local input names to project sources or media IDs.")
        for name in data[kind]:
            field = program[kind][name]
            if (
                not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,126}", name)
                or ".." in name
                or name
                in {
                    "scene.py",
                    "scene.pov",
                    "model.blend",
                    "params.jsonl",
                    "driver.py",
                    "frame.pov",
                }
                or name in resources
                or name in docs
            ):
                field.fail("Choose a unique, simple filename for each staged input.")
            if kind == "includes":
                suffix = ".inc" if renderer == "povray" else ".py"
                if Path(name).suffix != suffix:
                    field.fail(f"Use a {suffix} include.")
                docs[name] = _source(project, field, suffix)
            else:
                mid = field.text()
                rec = record(project, mid)
                if Path(name).suffix.lower() != "." + rec["extension"] or rec["extension"] in (
                    "py",
                    "pyc",
                    "pov",
                    "inc",
                    "so",
                ):
                    field.fail("Use the registered extension. Put source code in includes.")
                resources[name] = dict(media=mid, sha256=rec["sha256"])
    return dict(renderer=renderer, sources=docs, resources=resources)


def picture_snapshot(project, route, job):
    ref = job["content"]["program"]
    key = ref.text()
    if key not in route.value["programs"]:
        ref.fail("Unknown local render program.")
    program = route["programs"][key]
    info = template(project, program)
    params = controls(project, job, program)
    if job.value.get("inputs"):
        job.fail("Declare model and resources on the program.")
    req = job.value.get("requirements", {})
    still = job.value["operation"] == "image.render"
    if set(req) - {"width", "height", "duration_seconds"} or ("width" in req) != ("height" in req):
        job.fail("Local renders accept width and height together and duration_seconds for video.")
    sizes = project.manifest.value["render"]
    width, height = [req.get(k, sizes[k]) for k in ("width", "height")]
    if any(n < 16 or n > 16384 or not still and n % 2 for n in (width, height)):
        job.fail("Use dimensions from 16 to 16384 pixels, even for MP4.")
    if still:
        first = job.value["content"].get("frame", 0)
        if type(first) is not int or first < 0 or first > 10**9 or "duration_seconds" in req:
            job.fail("Choose a nonnegative frame for a still. Omit duration_seconds.")
        count = 1
    else:
        if "frame" in job.value["content"] or "duration_seconds" not in req:
            job.fail("Video jobs need duration_seconds and start at frame zero.")
        first = 0
        total = Fraction(str(req["duration_seconds"])) * project.fps
        count = round(total)
        if count < 1 or count > 100000 or abs(count - total) > Fraction(1, 1000000):
            job.fail("Choose a duration of 1 to 100000 whole frames.")
    return dict(
        program=dict(id=key, **info),
        render_parameters=params,
        picture=dict(width=width, height=height, fps=str(project.fps), first=first, frames=count),
    )
