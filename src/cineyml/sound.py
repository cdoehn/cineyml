"""Tonquellen, absolute Samplepositionen und Pegelverläufe einer Schnittfolge."""

from dataclasses import dataclass, field
from fractions import Fraction

from .cut import Cut, boundary
from .project.data import Field
from .sources import Source, number


@dataclass(frozen=True)
class Track:
    source: Source
    first: int
    stop: int
    skip: int
    loop: bool
    volume: Fraction
    fade_in: int
    fade_out: int
    group: str = "effects"
    tempo: tuple = ()
    effects: list = field(default_factory=list)


@dataclass
class Bus:
    tracks: list[Track] = field(default_factory=list)
    fades: list[tuple[str, int, int]] = field(default_factory=list)

    def fade(self, ref: Field, kind: str, first: int, stop: int):
        if stop <= first:
            ref.fail("Audio fade contains no samples.")
        if any(start < stop and end > first for _, start, end in self.fades):
            ref.fail("Conflicting audio fades.")
        covered = first
        for track in sorted(self.tracks, key=lambda t: t.first):
            if track.first <= covered:
                covered = max(covered, track.stop)
        if covered < stop:
            ref.fail("Insufficient continuous audio for fade. Check pre-roll and tail.")
        self.fades.append((kind, first, stop))


def _sources(cut, item):
    clip = item.clip
    row = clip.shot.source
    rate = cut.audio_fps
    if not clip.alternate_audio and clip.original:
        clip = clip.original
    if (clip.alternate_audio or row.value.get("video_audio")) and clip.picture.path:
        yield Track(
            clip.picture,
            item.first_sample,
            item.end_sample,
            boundary(clip.source_start, rate),
            False,
            Fraction(1),
            0,
            0,
            tempo=clip.tempo,
        )
    for sound in clip.sounds:
        ref = sound.settings
        source = sound.source
        if not source.path:
            continue
        if source.media.duration is None:
            ref.fail("Cannot determine audio duration.")
        length = Fraction(str(source.media.duration))
        start = item.start + number(ref, "at")
        if sound.group == "j_cut":
            start = max(Fraction(0), start - number(ref, "before"))
        end = start + length
        loop = ref.value.get("loop", False)
        if sound.group == "ambience":
            limit = item.end
            if "l_cut" in row.value:
                limit += number(row["l_cut"], "duration")
            end = limit if loop else min(end, limit)
        first = boundary(start, rate)
        stop = min(cut.samples, boundary(end, rate))
        if first >= stop:
            continue
        fade_in = boundary(start + number(ref, "fade_in"), rate) - first
        fade_out = stop - boundary(
            max(start, min(end, cut.duration) - number(ref, "fade_out")), rate
        )
        yield Track(
            source,
            first,
            stop,
            0,
            loop,
            number(ref, "volume", 1),
            min(fade_in, stop - first),
            fade_out,
            "dialogue"
            if "dialogue" in ref.value
            else "ambience"
            if sound.group == "ambience"
            else "effects",
        )


def mix(cut: Cut) -> list[Bus]:
    buses = [Bus(list(_sources(cut, item))) for item in cut.placements]
    for i, item in enumerate(cut.placements):
        fade = item.audio_transition
        if not fade:
            continue
        ref = item.clip.shot.source["audio_transition"]
        if fade.kind == "fade_in":
            start = cut.placements[i + 1].start
            first = boundary(start, cut.audio_fps)
            stop = boundary(start + fade.duration, cut.audio_fps)
        else:
            first = boundary(item.end - fade.duration, cut.audio_fps)
            stop = item.end_sample
        if fade.kind in {"fade_out", "crossfade"}:
            buses[i].fade(ref, "out", first, stop)
        if fade.kind in {"fade_in", "crossfade"}:
            buses[i + 1].fade(ref, "in", first, stop)
    return buses
