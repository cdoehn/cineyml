"""Exakte Filmpositionen und die davon abgeleiteten Bild- und Samplegrenzen."""

from dataclasses import dataclass, replace
from fractions import Fraction

from .camera import Camera, camera
from .homography import Homography, homography
from .project.data import Field, ProjectError
from .project.loader import Project
from .sources import Clip, number

FADE = {"fade_to_black", "fade_to_white", "fade_from_black", "fade_from_white"}
DIP = {"dip_to_black", "dip_to_white"}


def boundary(time: Fraction, rate: Fraction | int) -> int:
    value = time * rate
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


@dataclass(frozen=True)
class Transition:
    kind: str
    duration: Fraction


@dataclass(frozen=True)
class Placement:
    clip: Clip
    start: Fraction
    end: Fraction
    first_frame: int
    end_frame: int
    first_sample: int
    end_sample: int
    transition: Transition | None
    audio_transition: Transition | None
    camera: Camera | None
    homography: Homography | None = None

    @property
    def projection(self):
        return None if self.homography is None or self.homography.neutral else self.homography

    def shot_time(self, film_time: Fraction):
        return film_time - self.start

    def source_time(self, film_time: Fraction):
        from .tempo import source_time

        return source_time(self.clip, self.shot_time(film_time))


@dataclass(frozen=True)
class Cut:
    placements: list[Placement]
    fps: Fraction
    audio_fps: int
    frames: int
    samples: int
    layout: object = None
    finish: object = None

    @property
    def duration(self):
        return self.frames / self.fps


def _describe(*clips):
    return " · ".join(f"{c.shot.source.file} · {c.shot.source.key} · {c.shot.id}" for c in clips)


def _transition(row: Field, key: str, clip: Clip, next_clip: Clip | None, notes: list[str]):
    if key not in row.value:
        return None
    setting = row[key]
    kind = setting["type"].text()
    picture = key == "transition"
    kinds = FADE | DIP | {"crossfade", "cut"} if picture else {"fade_in", "fade_out", "crossfade"}
    if kind not in kinds:
        setting["type"].fail(f"Unknown transition “{kind}”.")
    if kind == "cut":
        if number(setting, "duration") != 0:
            setting.fail("A hard cut has no duration.")
        return None
    if next_clip is None and (kind in DIP or kind in {"crossfade", "fade_in"}):
        notes.append(f"{_describe(clip)} – {kind} has no following shot and will be skipped.")
        return None
    duration = number(setting, "duration")
    if duration <= 0:
        setting.fail("The transition needs a positive duration.")
    if kind in FADE and duration > clip.duration:
        setting.fail(f"Fade exceeds shot “{clip.shot.id}”.")
    if picture and kind == "crossfade" and duration > min(clip.duration, next_clip.duration):
        setting.fail(f"Crossfade too long between {_describe(clip, next_clip)}.")
    return Transition(kind, duration)


def arrange(project: Project, clips: list[Clip], notes: list[str]) -> Cut:
    profile = project.manifest["render"]
    fps = number(profile, "fps")
    audio_fps = profile.value["audio_fps"]
    cursor = Fraction(0)
    placements = []
    previous = None
    for i, clip in enumerate(clips):
        row = clip.shot.source
        if clip.duration is None:
            row.fail("Cannot determine duration.")
        following = clips[i + 1] if i + 1 < len(clips) else None
        image = _transition(row, "transition", clip, following, notes)
        audio = _transition(row, "audio_transition", clip, following, notes)
        start = cursor
        end = start + clip.duration
        first, stop = boundary(start, fps), boundary(end, fps)
        if first == stop:
            row.fail(f"Shot “{clip.shot.id}” contains no frames.")
        cursor = end
        if image and image.kind == "crossfade":
            cursor -= image.duration
            if (
                previous
                and previous.kind == "crossfade"
                and previous.duration + image.duration > clip.duration
            ):
                refs = _describe(clips[i - 1], clip, following)
                raise ProjectError(f"Three overlapping fades at {refs}.")
            if boundary(cursor, fps) >= stop:
                row["transition"].fail(
                    f"Crossfade without a frame at {_describe(clip, following)}."
                )
        elif image and image.kind in DIP:
            cursor += image.duration
        elif image and image.kind in FADE:
            edge = start + image.duration if "_from_" in image.kind else end - image.duration
            if boundary(edge, fps) == (first if "_from_" in image.kind else stop):
                row["transition"].fail("Fade contains no frames.")
        previous = image
        if clip.framing and clip.framing["keys"][-1]["frame"] >= stop - first:
            row.fail("Focus key outside this shot occurrence.")
        last_sample = boundary(end if following else stop / fps, audio_fps)
        placements.append(
            Placement(
                clip,
                start,
                end,
                first,
                stop,
                boundary(start, audio_fps),
                last_sample,
                image,
                audio,
                camera(row, clip.duration),
                homography(
                    row, clip.duration, fps, profile.value["width"], profile.value["height"]
                ),
            )
        )
    frames = boundary(cursor, fps)
    from .tracks import layout

    cut = Cut(placements, fps, audio_fps, frames, boundary(frames / fps, audio_fps))
    from .finishing import finishing

    cut = replace(cut, layout=layout(project, cut, notes))
    return replace(cut, finish=finishing(project, cut))
