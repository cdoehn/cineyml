"""Die Fassung als OTIO-Komposition mit echten Medien und optionalen Ersatzclips."""

import json
import os
from collections import Counter
from fractions import Fraction
from math import fsum, isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from ..cut import DIP, FADE
from ..project.data import Field, ProjectError
from ..sound import mix
from .ffmpeg import Graph
from .pictures import _effect, pictures
from .stems import write_stems
from .window import select


def time(frames, fps):
    return dict(OTIO_SCHEMA="RationalTime.1", rate=float(fps), value=float(frames))


def span(first, count, fps):
    return dict(OTIO_SCHEMA="TimeRange.1", start_time=time(first, fps), duration=time(count, fps))


def base(schema, name, metadata=None):
    return dict(OTIO_SCHEMA=schema, name=name, metadata={"cineyml": metadata} if metadata else {})


def item(schema, name, source=None, metadata=None):
    return dict(
        **base(schema, name, metadata),
        source_range=source,
        effects=[],
        markers=[],
        enabled=True,
        color=None,
    )


def track(name, kind, children):
    return dict(**item("Track.1", name), kind=kind, children=children)


def clip(name, path, start, length, fps, metadata=None):
    ref = dict(
        **base("ExternalReference.1", ""),
        available_range=None,
        available_image_bounds=None,
        target_url=quote(path, safe="/.-_"),
    )
    return dict(
        **item("Clip.2", name, span(start, length, fps), metadata),
        media_references={"DEFAULT_MEDIA": ref},
        active_media_reference_key="DEFAULT_MEDIA",
    )


def gap(length, fps):
    return [item("Gap.1", "", span(0, length, fps))] if length > 0 else []


def dissolve(first, end, fps):
    length = end - first
    return dict(
        **base("Transition.1", "Crossfade", dict(first_frame=first, end_frame=end)),
        transition_type="SMPTE_Dissolve",
        in_offset=time(length // 2, fps),
        out_offset=time(length - length // 2, fps),
    )


def feature(graph, folder, name, item=None):
    # Video allein. Tonspuren bleiben getrennt editierbar.
    if item is None:
        pictures(graph)
        signal = "[video]"
    else:
        signal = _effect(graph, item, 0)
    with TemporaryDirectory(dir=folder) as temp:
        graph.run_graph(
            Path(temp),
            [
                "-map",
                signal,
                "-an",
                "-map_metadata",
                "-1",
                "-c:v",
                "ffv1",
                "-level",
                "3",
                "-pix_fmt",
                "yuv444p",
                "-r",
                str(graph.cut.fps),
                str(folder / name),
            ],
        )


def verify_edit(document, project, cut, target):
    """Prüfe Zeitbasis und tatsächliche Referenzen unabhängig vom Dateihash."""
    refs = Counter()
    edits = document["metadata"]["cineyml"]
    replacements = {r["path"] for r in edits["replacements"]}
    originals = {
        Path(os.path.relpath(project.media_path(Field(k, "Approval")), target)).as_posix()
        for k in project.bindings
    }

    def frames(point):
        if point["rate"] != float(cut.fps) or not 0 <= point["value"] < float("inf"):
            raise ProjectError("Invalid time base in edit.otio.")
        return point["value"]

    tracks = document["tracks"]["children"]
    if (
        frames(document["global_start_time"]) != 0
        or not tracks
        or [dict(name=t["name"], kind=t["kind"]) for t in tracks] != edits["tracks"]
    ):
        raise ProjectError("Incomplete tracks in edit.otio.")
    for row in tracks:
        lengths = []
        for entry in row["children"]:
            typ = entry["OTIO_SCHEMA"]
            if typ == "Transition.1":
                interval = entry["metadata"]["cineyml"]
                point = fsum(lengths)
                if (point - frames(entry["in_offset"]), point + frames(entry["out_offset"])) != (
                    interval["first_frame"],
                    interval["end_frame"],
                ):
                    raise ProjectError("Transition mismatch in edit.otio.")
                continue
            frames(entry["source_range"]["start_time"])
            lengths.append(frames(entry["source_range"]["duration"]))
            if typ == "Gap.1":
                continue
            if typ != "Clip.2":
                raise ProjectError("Unknown edit item in edit.otio.")
            ref = entry["media_references"][entry["active_media_reference_key"]]
            url = unquote(ref["target_url"])
            if ref["OTIO_SCHEMA"] != "ExternalReference.1" or (
                url not in originals and url not in replacements
            ):
                raise ProjectError("Unbound media reference in edit.otio.")
            refs[url] += 1
        if not isclose(fsum(lengths), cut.frames, rel_tol=0, abs_tol=1e-7):
            raise ProjectError(f"Wrong track length in edit.otio · {row['name']}.")
    for record in edits["replacements"]:
        path = record["path"]
        if (
            refs[path] != 1
            or record["project_path"] != (target / path).relative_to(project.root).as_posix()
        ):
            raise ProjectError(f"Missing or repeated replacement in edit.otio · {path}.")


class Editorial:
    def __init__(self, project, cut, folder, target, bake):
        self.project = project
        self.cut = cut
        self.folder = folder
        self.target = target
        self.bake = bake
        self.fps = cut.fps
        self.notes = []
        self.baked = []
        self.transitions = []
        self.tracks = []
        self.settings = project.manifest.value["render"]

    def path(self, path):
        return Path(os.path.relpath(path, self.target)).as_posix()

    def graph(self):
        return Graph(self.cut, self.settings, select(self.cut, self.settings))

    def issue(self, tracks, shots, first, stop, effects):
        detail = dict(
            tracks=tracks,
            occurrences=shots,
            first_frame=float(first),
            end_frame=float(stop),
            effects=effects,
        )
        self.notes.append(detail)
        return detail

    def replacement(self, detail, path):
        self.baked.append(
            dict(
                **detail,
                path=path,
                project_path=(self.target / path).relative_to(self.project.root).as_posix(),
            )
        )

    def video(self):
        cut = self.cut
        style = cut.finish
        layers = cut.layout.video
        full = []
        if style.look:
            full.append("global look")
        if style.grain:
            full.append("grain")
        if style.titles:
            full.append("titles")
        if style.output != "bt709":
            full.append("output conversion")
        if any(p.transition and p.transition.kind == "dip_to_white" for p in cut.placements):
            full.append("white gap")
        features = []
        for i, p in enumerate(cut.placements):
            row = p.clip.shot.source.value
            fx = [
                k
                for k in ("color", "motion", "shake", "homography", "speed", "frame_map", "profile")
                if k in row
            ]
            if p.clip.framing:
                fx.append("variant framing")
            if p.transition and p.transition.kind in DIP | FADE:
                fx.append(p.transition.kind)
            if p.clip.direction.sequence in style.sequences:
                fx.append("sequence look")
            if p.transition and p.transition.kind == "crossfade":
                self.transitions.append(
                    dict(
                        first_frame=cut.placements[i + 1].first_frame,
                        end_frame=p.end_frame,
                        type="crossfade",
                    )
                )
            active = [
                layer
                for layer in layers
                if layer.first < p.end_frame and layer.stop > p.first_frame
            ]
            if active:
                fx.append("layer transform, opacity and compositing")
            if any(layer.mask for layer in active):
                fx.append("mask")
            detail = None
            if fx:
                detail = self.issue(
                    ["main", *[layer.name for layer in active]],
                    [p.clip.shot.id],
                    p.first_frame,
                    p.end_frame,
                    fx,
                )
            features.append(detail)
        if full:
            detail = self.issue(
                ["main", *[layer.name for layer in layers]],
                [p.clip.shot.id for p in cut.placements],
                0,
                cut.frames,
                full,
            )
            if self.bake:
                name = "picture.mkv"
                feature(self.graph(), self.folder, name)
                effects = sorted(
                    set(
                        full
                        + [f for row in features if row for f in row["effects"]]
                        + [d["type"] for d in self.transitions]
                    )
                )
                self.replacement(dict(detail, effects=effects), name)
                self.tracks.append(
                    track(
                        "main",
                        "Video",
                        [
                            clip(
                                "picture",
                                name,
                                0,
                                cut.frames,
                                self.fps,
                                {"transitions": self.transitions},
                            )
                        ],
                    )
                )
                return
        children = []
        cursor = 0
        for i, p in enumerate(cut.placements):
            name = p.clip.shot.id
            start = max(cursor, p.first_frame)
            children.extend(gap(start - cursor, self.fps))
            stop = p.end_frame
            transition = None
            if p.transition and p.transition.kind == "crossfade":
                other = cut.placements[i + 1].first_frame
                stop = other + (p.end_frame - other) // 2
                transition = dissolve(other, p.end_frame, self.fps)
            source = p.clip.source_start * self.fps + start - p.first_frame
            path = self.path(p.clip.picture.path)
            if features[i] and self.bake:
                path = f"picture-{i + 1}.mkv"
                feature(self.graph(), self.folder, path, p)
                self.replacement(features[i], path)
                source = start - p.first_frame
            meta = dict(
                first_frame=p.first_frame,
                end_frame=p.end_frame,
                source_start=str(p.clip.source_start),
                source_duration=str(p.clip.source_length),
                original=self.path(p.clip.picture.path),
            )
            children.append(clip(name, path, source, stop - start, self.fps, meta))
            if transition:
                children.append(transition)
            cursor = stop
        children.extend(gap(cut.frames - cursor, self.fps))
        self.tracks.append(track("main", "Video", children))
        if not self.bake:
            for layer in layers:
                start, end = layer.first, layer.stop
                data = gap(start, self.fps)
                data.append(
                    clip(
                        layer.name,
                        self.path(layer.source.path),
                        layer.offset * self.fps,
                        end - start,
                        self.fps,
                    )
                )
                data.extend(gap(cut.frames - end, self.fps))
                self.tracks.append(track(layer.name, "Video", data))

    def audio_dissolves(self, buses):
        # Ein lückenloser Einzelton je Shot lässt sich an denselben Schnittkanten
        # wie das Bild ohne zusätzliche gerenderte Mischspur übergeben.
        cut = self.cut
        if not any(b.fades for b in buses):
            return False
        for i, (p, bus) in enumerate(zip(cut.placements, buses, strict=True)):
            if len(bus.tracks) != 1:
                return False
            t = bus.tracks[0]
            if (
                t.loop
                or t.tempo
                or t.volume != 1
                or t.fade_in
                or t.fade_out
                or cut.layout.groups.get(t.group)
            ):
                return False
            if (t.first, t.stop) != (p.first_sample, p.end_sample):
                return False
            expected = []
            if i and cut.placements[i - 1].end_sample > p.first_sample:
                expected.append(("in", p.first_sample, cut.placements[i - 1].end_sample))
            if i + 1 < len(buses) and cut.placements[i + 1].first_sample < p.end_sample:
                expected.append(("out", cut.placements[i + 1].first_sample, p.end_sample))
            if expected != bus.fades:
                return False
        children = []
        cursor = 0
        for i, (p, bus) in enumerate(zip(cut.placements, buses, strict=True)):
            t = bus.tracks[0]
            a = max(cursor, p.first_frame)
            children.extend(gap(a - cursor, self.fps))
            b = p.end_frame
            after = None
            if i + 1 < len(buses) and cut.placements[i + 1].first_frame < b:
                start = cut.placements[i + 1].first_frame
                after = dissolve(start, b, self.fps)
                b = start + (b - start) // 2
            start = t.skip * self.fps / cut.audio_fps + a - p.first_frame
            children.append(
                clip(
                    p.clip.shot.id,
                    self.path(t.source.path),
                    start,
                    b - a,
                    self.fps,
                    dict(group=t.group, first_sample=t.first, end_sample=t.stop),
                )
            )
            if after:
                children.append(after)
            cursor = b
        self.tracks.append(track("shot-audio", "Audio", children))
        return True

    def audio(self, profile):
        cut = self.cut
        signals = []
        buses = mix(cut)
        for i, bus in enumerate([] if self.audio_dissolves(buses) else buses):
            for j, t in enumerate(bus.tracks):
                signals.append(
                    (
                        f"shot-{i + 1}-{j + 1}",
                        [t],
                        t.group,
                        {},
                        [cut.placements[i].clip.shot.id],
                        bool(bus.fades),
                    )
                )
        for lane in cut.layout.audio:
            signals.append((lane.name, lane.tracks, lane.group, lane.mix, [], False))
        native = "mixes"
        for name, tracks, group, settings, shots, fade in signals:
            fx = []
            if fade:
                fx.append("audio transition")
            for key, level in (("track", settings), ("group", cut.layout.groups.get(group, {}))):
                for parameter in level:
                    if parameter == "effects":
                        fx.extend(key + " " + f["type"] for f in level["effects"] if f["enabled"])
                    else:
                        fx.append(key + " " + parameter)
            if any(t.tempo for t in tracks):
                fx.append("audio speed")
            if any(t.loop for t in tracks):
                fx.append("loop")
            if any(t.fade_in or t.fade_out or t.volume != 1 for t in tracks):
                fx.append("clip gain or fade")
            if fx:
                detail = self.issue([name], shots, 0, cut.frames, fx)
                if self.bake:
                    if profile.sample_rate != cut.audio_fps or profile.samples != cut.samples:
                        native = "editor-audio"
                        if not (self.folder / native).exists():
                            (self.folder / native).mkdir()
                            write_stems(self.project, cut, self.folder / native)
                    path = f"{native}/track-{name}.wav"
                    self.replacement(detail, path)
                    self.tracks.append(
                        track(
                            name,
                            "Audio",
                            [clip(name, path, 0, cut.frames, self.fps, dict(group=group))],
                        )
                    )
                    continue
            # Überlappungen innerhalb einer Audiospur in parallelen OTIO-Spuren ablegen.
            rows = []
            for t in sorted(tracks, key=lambda t: t.first):
                pos = t.first * self.fps / cut.audio_fps
                end = min(cut.frames, t.stop * self.fps / cut.audio_fps)
                row = next((r for r in rows if r[0] <= pos), None)
                if row is None:
                    row = [0, []]
                    rows.append(row)
                row[1].extend(gap(pos - row[0], self.fps))
                duration = end - pos
                if t.loop and not self.bake:
                    available = Fraction(str(t.source.media.duration)) * self.fps
                    duration = min(duration, available)
                row[1].append(
                    clip(
                        name,
                        self.path(t.source.path),
                        t.skip * self.fps / cut.audio_fps,
                        duration,
                        self.fps,
                        dict(group=group, first_sample=t.first, end_sample=t.stop),
                    )
                )
                row[0] = pos + duration
            for index, (end, children) in enumerate(rows or [(0, [])]):
                children.extend(gap(cut.frames - end, self.fps))
                self.tracks.append(
                    track(name if not index else f"{name}.{index + 1}", "Audio", children)
                )

    def write(self, profile):
        self.video()
        self.audio(profile)
        report = dict(
            **({"variant": self.project.variant} if self.project.variant else {}),
            bake_requested=self.bake,
            transitions=self.transitions,
            limitations=self.notes,
            replacements=self.baked,
            tracks=[dict(name=t["name"], kind=t["kind"]) for t in self.tracks],
        )
        data = dict(
            **base("Timeline.1", self.project.cut_id, report),
            global_start_time=time(0, self.fps),
            tracks=dict(**item("Stack.1", "tracks"), children=self.tracks),
        )
        (self.folder / "edit.otio").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        )
        return report
