"""Small editorial index in the receipt. No image sampling on the render path."""

from fractions import Fraction

from ..cut import arrange, boundary
from ..project.data import ProjectError
from ..sources import resolve_clips
from ..variants import preset
from .dependencies import digest


def editorial(project, cut):
    config = preset(project)
    doc = project.manifest.value
    # Ignore edits to other variants. Bind the actual manifest and documents
    # read for this edit, as well as immutable inputs of the chosen takes.
    inputs = {k: v for k, v in project.inputs.items() if k != "cineyml.yml"}
    manifest = {k: v for k, v in doc.items() if k not in ("variants", "default_variant", "cuts")}
    from ..analysis_cache import token

    fp = token([inputs, manifest, config, project.bindings])
    shots = []
    marks = []

    def mark(kind, name, frame, occurrence=None):
        marks.append(dict(kind=kind, name=name, frame=frame, occurrence=occurrence))

    for pos, item in enumerate(cut.placements):
        c = item.clip
        s = c.picture
        key = c.shot.id
        shot = dict(
            occurrence=key,
            shot=c.shot.definition,
            scene=c.shot.scene,
            sequence=c.direction.sequence,
            first=item.first_frame,
            end=item.end_frame,
            start_time=str(item.start),
            end_time=str(item.end),
            source=dict(
                asset=s.asset, candidate=s.candidate, media=s.media_id, sha256=s.sha256, kind=s.kind
            ),
            framing=c.framing,
            transition=item.transition.kind if item.transition else None,
        )
        shots.append(shot)
        if pos:
            mark("cut", "cut", item.first_frame, key)
        if item.transition:
            t = item.transition
            lo, hi = item.end - t.duration, item.end
            if "_from_" in t.kind:
                lo, hi = item.start, item.start + t.duration
            elif t.kind.startswith("dip"):
                lo, hi = item.end, item.end + t.duration
            for edge, time in (("start", lo), ("end", hi)):
                mark("transition", t.kind + "-" + edge, boundary(time, cut.fps), key)
        for sound in c.sounds:
            from ..sources import number

            at = item.start + number(sound.settings, "at")
            mark(
                "cue",
                sound.source.media_id or sound.source.asset or sound.group,
                boundary(at, cut.fps),
                key,
            )
    for (occurrence, name), frame in cut.layout.events.items():
        mark("event", name, frame, occurrence)
    for lane in cut.layout.audio:
        for track in lane.tracks:
            mark("cue", lane.name, boundary(Fraction(track.first, cut.audio_fps), cut.fps))
    for layer in cut.layout.video:
        mark("cue", layer.name if hasattr(layer, "name") else layer.id, layer.first)
    for title in cut.finish.titles:
        mark("cue", "title", title["first"])
    return dict(
        schema=1,
        fingerprint=fp,
        fps=str(cut.fps),
        frames=cut.frames,
        safe_area=config.get("safe_area", {}),
        shots=shots,
        marks=marks,
    )


def current(project, kind):
    project.metadata_only = project.portable
    clips, notes, _ = resolve_clips(project, kind)
    cut = arrange(project, clips, notes)
    return editorial(project, cut), cut


def receipt(body, file_digest):
    return {"editorial": body, "binding": digest([file_digest, body])} if body else {}


def binding(record):
    body = record.get("editorial")
    if body is None and "binding" not in record:
        return None
    if (
        not isinstance(body, dict)
        or body.get("schema") != 1
        or record.get("binding") != digest([record.get("sha256"), body])
    ):
        raise ProjectError("Invalid editorial receipt.")
    return body
