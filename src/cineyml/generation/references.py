"""Ordered, local research material, entirely separate from provider inputs."""

from ..assets import Catalog
from ..media import count_frames, probe
from ..project.data import ProjectError
from ..project.paths import resolve
from ..timecode import frames


def validate_references(project, prompts):
    catalog = None
    cache = {}
    counts = {}
    for name, prompt in prompts.items():
        if "references" not in prompt.value:
            continue
        for index, ref in enumerate(prompt["references"].items()):
            try:
                data = ref.fields(
                    ("kind",), ("file", "asset", "candidate", "purpose", "frame", "timecode")
                )
                kind = ref["kind"].text()
                if kind not in {"image", "video", "audio", "file", "frame"}:
                    ref.fail("Expected image, video, audio, file or frame.")
                if ("file" in data) == ("asset" in data) or (
                    "candidate" in data and "asset" not in data
                ):
                    ref.fail("Supply one file or one asset, with an optional candidate for assets.")
                if "purpose" in data:
                    ref["purpose"].text()
                selectors = set(data) & {"frame", "timecode"}
                if len(selectors) != int(kind == "frame"):
                    ref.fail(
                        "Only a frame reference requires exactly one frame number or timecode."
                    )
                if "asset" in data:
                    catalog = catalog or Catalog(project)
                    asset = catalog.get_asset(ref["asset"].text())
                    if "candidate" in data:
                        key = ref["candidate"]
                    elif "approval" in asset.value:
                        key = asset["approval"]["candidate"]
                    else:
                        ref.fail("Specify a candidate for an asset without approval.")
                    candidate = catalog.get_candidate(data["asset"], key)
                    path = candidate.path
                    if path not in cache:
                        cache[path] = candidate.verify()
                else:
                    path = resolve(project.root, ref["file"])
                    if not path.is_file():
                        ref.fail("Reference file is missing.")
                    if kind == "file":
                        continue
                    project.sources.add(path.relative_to(project.root))
                if kind == "file":
                    continue
                if path not in cache:
                    cache[path] = probe(path)
                media = cache[path]
                if media.kind != ("video" if kind == "frame" else kind):
                    ref.fail("Reference media type mismatch.")
                if kind == "frame":
                    key = next(iter(selectors))
                    if (key == "frame" and type(data[key]) is not int) or (
                        key == "timecode" and not isinstance(data[key], str)
                    ):
                        ref.fail("Use a zero-based integer frame or HH:MM:SS:FF timecode.")
                    if not media.frame_rate and key == "timecode":
                        ref.fail("No video frame rate.")
                    pos = frames(ref[key], media.frame_rate)
                    if path not in counts:
                        counts[path] = media.frame_count or count_frames(path)
                    if pos >= counts[path]:
                        ref[key].fail("Frame outside the video.")
            except (ProjectError, OSError) as exc:
                raise ProjectError(f"Prompt “{name}”, reference [{index}] — {exc}") from exc
