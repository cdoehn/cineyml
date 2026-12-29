"""Eingaben eines halboffenen Abschnitts aus der aufgelösten Montage bestimmen."""

import json
from dataclasses import fields, is_dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from ..cut import boundary
from ..sound import mix


def digest(data):
    def canonical(v):
        if isinstance(v, bytes):
            return sha256(v).hexdigest()
        if isinstance(v, Path) and v.parent.name == "cache" and v.parent.parent.name == ".cineyml":
            return v.name
        if isinstance(v, (Fraction, Path)):
            return str(v)
        if isinstance(v, set):
            return sorted(v)
        if is_dataclass(v):
            return {f.name: getattr(v, f.name) for f in fields(v)}
        raise TypeError(type(v).__name__)

    return sha256(
        json.dumps(data, sort_keys=True, default=canonical, separators=(",", ":")).encode()
    ).hexdigest()


def tail(rate, *levels):
    duration = 0
    for level in levels:
        if level.get("duck"):
            return None
        for fx in level.get("effects", []):
            if not fx["enabled"]:
                continue
            if fx["type"] not in ("echo", "reverb"):
                return None
            duration += fx["delay_ms"] * (9.3 if fx["type"] == "reverb" else 1)
    return int(rate * duration / 1000) + 1 if duration else 0


def dependencies(graph, report, kind, window):
    cut = graph.cut
    style = cut.finish

    def visible(a, b):
        return a < window.end_frame and b > window.first_frame

    images = []
    for item in cut.placements:
        clip = item.clip
        transition = item.transition
        end = item.end_frame
        if transition and transition.kind.startswith("dip_"):
            end = boundary(item.end + transition.duration, cut.fps)
        if visible(item.first_frame, end):
            name = clip.shot.id
            images.append(
                [
                    name,
                    item.first_frame,
                    item.end_frame,
                    clip.source_start,
                    clip.source_length,
                    clip.tempo,
                    clip.picture,
                    clip.framing,
                    item.camera,
                    item.homography,
                    transition,
                    style.shots[name],
                    style.effects.get(name),
                    style.sequences.get(clip.direction.sequence),
                ]
            )
    layers = [layer for layer in cut.layout.video if visible(layer.first, layer.stop)]
    captions = [
        t
        for t in style.titles + style.subtitles.get(graph.language, [])
        if visible(t["first"], t["stop"])
    ]
    sounds = []
    groups = cut.layout.groups
    # IIR-Filter und Dynamikprozessoren haben keinen exakt begrenzten Nachlauf.
    duck = groups.get("music", {}).get("duck") or any(
        "duck" in lane.mix for lane in cut.layout.audio
    )

    def include(track, name, group, settings, fades):
        if track.first >= window.end_sample:
            return
        grouping = groups.get(group, {})
        after = tail(cut.audio_fps, settings, grouping)
        if (
            after is None
            or group == "dialogue"
            and duck
            or track.stop + after > window.first_sample
        ):
            sounds.append([name, track, group, settings, grouping, fades])

    for i, bus in enumerate(mix(cut)):
        for j, track in enumerate(bus.tracks):
            include(track, f"shot-{i + 1}-{j + 1}", track.group, {}, bus.fades)
    for lane in cut.layout.audio:
        for track in lane.tracks:
            include(track, lane.name, lane.group, lane.mix, [])
    elements = dict(
        tools=report["versions"],
        profile=[
            kind,
            report["cut"],
            report.get("variant"),
            report["settings"],
            window,
            graph.solo,
            graph.mute,
            graph.language,
            style.output,
            style.active,
            graph.width,
            graph.height,
        ],
        pictures=images,
        layers=layers,
        look=[style.look, style.grain, style.global_effects],
        texts=captions,
        sound=[sounds, cut.layout.master],
    )
    return {k: digest(value) for k, value in elements.items()}
