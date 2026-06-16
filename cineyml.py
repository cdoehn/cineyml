import sys
import math
import yaml
import numpy as np
from pathlib import Path
from PIL import Image

from moviepy import (
    VideoFileClip,
    ImageClip,
    AudioFileClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ColorClip,
    concatenate_audioclips,
)

from moviepy.video.fx import FadeIn, FadeOut
from moviepy.audio.fx import AudioFadeIn, AudioFadeOut


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

WARNINGS = []
STRICT_MODE = False


def warn(message):
    if STRICT_MODE:
        raise FileNotFoundError(message)
    WARNINGS.append(message)
    print("WARNING:", message)


def file_exists(path):
    return Path(path).exists()


def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def ensure_dir(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def fit_clip_to_frame(clip, width, height):
    clip_ratio = clip.w / clip.h
    target_ratio = width / height

    if clip_ratio > target_ratio:
        clip = clip.resized(height=height)
    else:
        clip = clip.resized(width=width)

    return clip.cropped(
        x_center=clip.w / 2,
        y_center=clip.h / 2,
        width=width,
        height=height,
    )


def placeholder_clip(width, height, duration):
    return ColorClip(
        size=(width, height),
        color=(0, 0, 0),
        duration=duration,
    )


def interpolate_keyframes(keyframes, t, key, default=0.0):
    if not keyframes:
        return default

    keyframes = sorted(keyframes, key=lambda k: float(k.get("time", 0)))

    if t <= float(keyframes[0].get("time", 0)):
        return float(keyframes[0].get(key, default))

    if t >= float(keyframes[-1].get("time", 0)):
        return float(keyframes[-1].get(key, default))

    for i in range(len(keyframes) - 1):
        k1 = keyframes[i]
        k2 = keyframes[i + 1]

        t1 = float(k1.get("time", 0))
        t2 = float(k2.get("time", 0))

        if t1 <= t <= t2:
            v1 = float(k1.get(key, default))
            v2 = float(k2.get(key, default))

            if t2 == t1:
                return v2

            p = (t - t1) / (t2 - t1)
            return v1 + (v2 - v1) * p

    return default


def apply_motion(clip, item, width, height):
    motion = item.get("motion")
    if not motion:
        return clip

    keyframes = motion.get("keyframes")

    def make_frame(t):
        frame = clip.get_frame(t)
        h, w = frame.shape[:2]

        if keyframes:
            zoom = interpolate_keyframes(keyframes, t, "zoom", 1.0)
            anchor_x = interpolate_keyframes(keyframes, t, "anchor_x", 0.5)
            anchor_y = interpolate_keyframes(keyframes, t, "anchor_y", 0.5)
            move_x = interpolate_keyframes(keyframes, t, "x", 0.0)
            move_y = interpolate_keyframes(keyframes, t, "y", 0.0)

        else:
            zoom_start = float(motion.get("zoom_start", 1.0))
            zoom_speed = float(motion.get("zoom_speed", 0.0))
            zoom_min = float(motion.get("zoom_min", 1.0))
            zoom_max = float(motion.get("zoom_max", 3.0))

            # zoom_speed > 0 = zoom out
            # zoom_speed < 0 = zoom in
            zoom = zoom_start - zoom_speed * t
            zoom = max(zoom_min, min(zoom_max, zoom))

            anchor_x = float(motion.get("anchor_x", 0.5))
            anchor_y = float(motion.get("anchor_y", 0.5))

            move_x = float(motion.get("move_x_start", 0)) + float(motion.get("move_x_speed", 0)) * t
            move_y = float(motion.get("move_y_start", 0)) + float(motion.get("move_y_speed", 0)) * t

        new_w = max(1, int(w * zoom))
        new_h = max(1, int(h * zoom))

        img = Image.fromarray(frame)
        img = img.resize((new_w, new_h), Image.LANCZOS)

        anchor_px = new_w * anchor_x
        anchor_py = new_h * anchor_y

        target_px = width * anchor_x
        target_py = height * anchor_y

        x = int(target_px - anchor_px + move_x)
        y = int(target_py - anchor_py + move_y)

        canvas = Image.new("RGB", (width, height), (0, 0, 0))
        canvas.paste(img, (x, y))

        return np.array(canvas)

    return clip.transform(lambda gf, t: make_frame(t)).with_duration(clip.duration)


def apply_shake(clip, item, width, height):
    shake = item.get("shake")
    if not shake:
        return clip

    start = float(shake.get("start", 0))
    duration = float(shake.get("duration", clip.duration - start))
    strength = float(shake.get("strength", 8))
    fps = int(shake.get("fps", 25))
    seed = int(shake.get("seed", 1234))

    rng = np.random.default_rng(seed)

    frame_count = int(math.ceil(clip.duration * fps)) + 2

    random_offsets = rng.uniform(
        low=-strength,
        high=strength,
        size=(frame_count, 2),
    )

    enlarged = clip.resized(1.05)

    def pos(t):
        base_x = (width - enlarged.w) / 2
        base_y = (height - enlarged.h) / 2

        if start <= t <= start + duration:
            frame_index = min(int(t * fps), frame_count - 1)
            dx, dy = random_offsets[frame_index]
            return base_x + dx, base_y + dy

        return base_x, base_y

    return CompositeVideoClip(
        [enlarged.with_position(pos)],
        size=(width, height),
    ).with_duration(clip.duration)


def make_base_clip(item, width, height, fps):
    source = item["source"]
    ext = Path(source).suffix.lower()
    duration_value = item.get("duration")
    requested_duration = float(duration_value) if duration_value is not None else None
    fallback_duration = requested_duration if requested_duration is not None else 5.0

    if not file_exists(source):
        warn(f"Source file missing: {source}. Using black placeholder.")
        return placeholder_clip(width, height, fallback_duration).with_fps(fps)

    try:
        if ext in IMAGE_EXTS:
            clip = ImageClip(source).with_duration(requested_duration or fallback_duration).with_fps(fps)

        elif ext in VIDEO_EXTS:
            clip = VideoFileClip(source)

            if "start" in item or "end" in item:
                start = float(item.get("start", 0))
                end = item.get("end")
                clip = clip.subclipped(start, float(end) if end else None)

            if requested_duration is not None:
                clip = clip.with_duration(min(requested_duration, clip.duration))

        else:
            warn(f"Unknown media format: {source}. Using black placeholder.")
            return placeholder_clip(width, height, fallback_duration).with_fps(fps)

        clip = fit_clip_to_frame(clip, width, height)
        clip = apply_motion(clip, item, width, height)
        clip = apply_shake(clip, item, width, height)

        return clip

    except Exception as e:
        warn(f"Error loading {source}: {e}. Using black placeholder.")
        return placeholder_clip(width, height, fallback_duration).with_fps(fps)


def audio_clip(
    file,
    start,
    duration=None,
    volume=1.0,
    loop=False,
    fade_in=0,
    fade_out=0,
):
    if not file_exists(file):
        warn(f"Audio file missing: {file}. Skipping audio.")
        return None

    try:
        a = AudioFileClip(file)

        if loop and duration:
            loops = int(math.ceil(duration / a.duration))
            a = concatenate_audioclips([a] * loops).subclipped(0, duration)

        elif duration:
            a = a.subclipped(0, min(duration, a.duration))

        if fade_in and fade_in > 0:
            a = a.with_effects([AudioFadeIn(float(fade_in))])

        if fade_out and fade_out > 0:
            a = a.with_effects([AudioFadeOut(float(fade_out))])

        a = a.with_volume_scaled(float(volume))
        a = a.with_start(float(start))

        return a

    except Exception as e:
        warn(f"Error loading audio {file}: {e}. Skipping audio.")
        return None


def add_audio_track(tracks, clip):
    if clip is not None:
        tracks.append(clip)


def build_audio_for_scene(item, scene_start, scene_duration):
    tracks = []

    l_cut_duration = 0

    if "l_cut" in item:
        l_cut_duration = float(item["l_cut"].get("duration", 0))

    audio_transition = item.get("audio_transition", {})
    audio_fade_in = 0
    audio_fade_out = 0

    if audio_transition:
        atype = audio_transition.get("type")
        adur = float(audio_transition.get("duration", 0))

        if atype == "fade_in":
            audio_fade_in = adur

        elif atype == "fade_out":
            audio_fade_out = adur

        elif atype == "crossfade":
            audio_fade_in = adur
            audio_fade_out = adur

    for amb in item.get("ambience", []):
        add_audio_track(
            tracks,
            audio_clip(
                amb["file"],
                scene_start,
                duration=scene_duration + l_cut_duration,
                volume=amb.get("volume", 1.0),
                loop=amb.get("loop", False),
                fade_in=amb.get("fade_in", audio_fade_in),
                fade_out=amb.get("fade_out", audio_fade_out),
            ),
        )

    for sfx in item.get("sfx", []):
        add_audio_track(
            tracks,
            audio_clip(
                sfx["file"],
                scene_start + float(sfx.get("at", 0)),
                volume=sfx.get("volume", 1.0),
                fade_in=sfx.get("fade_in", 0),
                fade_out=sfx.get("fade_out", 0),
            ),
        )

    if "j_cut" in item:
        jc = item["j_cut"]
        add_audio_track(
            tracks,
            audio_clip(
                jc["file"],
                max(0, scene_start - float(jc.get("before", 1.0))),
                volume=jc.get("volume", 1.0),
                fade_in=jc.get("fade_in", 0),
                fade_out=jc.get("fade_out", 0),
            ),
        )

    return tracks


def apply_clip_transition_effects(clip, item):
    trans = item.get("transition", {})
    ttype = trans.get("type", "cut")
    dur = float(trans.get("duration", 0))

    if dur <= 0:
        return clip

    if ttype == "fade_to_black":
        return clip.with_effects([FadeOut(dur)])

    if ttype == "fade_from_black":
        return clip.with_effects([FadeIn(dur)])

    if ttype == "fade_to_white":
        return clip.with_effects([FadeOut(dur, final_color=(255, 255, 255))])

    if ttype == "fade_from_white":
        return clip.with_effects([FadeIn(dur, initial_color=(255, 255, 255))])

    return clip


def build_video_timeline(clips, timeline, width, height):
    final_clips = []
    current_time = 0.0

    for i, clip in enumerate(clips):
        item = timeline[i]
        trans = item.get("transition", {})
        ttype = trans.get("type", "cut")
        dur = float(trans.get("duration", 0))

        clip = apply_clip_transition_effects(clip, item)

        if ttype == "crossfade" and i > 0 and dur > 0:
            start = max(0, current_time - dur)
            clip = clip.with_start(start)
            current_time = start + clip.duration

        elif ttype == "dip_to_black" and dur > 0:
            black = ColorClip(
                size=(width, height),
                color=(0, 0, 0),
                duration=dur,
            ).with_start(current_time)

            final_clips.append(black)
            current_time += dur

            clip = clip.with_start(current_time)
            current_time += clip.duration

        elif ttype == "dip_to_white" and dur > 0:
            white = ColorClip(
                size=(width, height),
                color=(255, 255, 255),
                duration=dur,
            ).with_start(current_time)

            final_clips.append(white)
            current_time += dur

            clip = clip.with_start(current_time)
            current_time += clip.duration

        else:
            clip = clip.with_start(current_time)
            current_time += clip.duration

        final_clips.append(clip)

    total_duration = max(c.end for c in final_clips)

    return CompositeVideoClip(
        final_clips,
        size=(width, height),
    ).with_duration(total_duration)


def render(yaml_path):
    global STRICT_MODE

    data = load_yaml(yaml_path)
    project = data.get("project", {})

    STRICT_MODE = bool(project.get("strict", False))

    width = int(project.get("width", 1920))
    height = int(project.get("height", 1080))
    fps = int(project.get("fps", 25))
    audio_fps = int(project.get("audio_fps", 44100))
    output = project.get("output", "output/animatic.mp4")

    timeline = data["timeline"]

    video_clips = []
    audio_tracks = []

    current_audio_time = 0.0

    for item in timeline:
        clip = make_base_clip(item, width, height, fps)
        video_clips.append(clip)

        scene_duration = clip.duration

        audio_tracks.extend(
            build_audio_for_scene(
                item,
                current_audio_time,
                scene_duration,
            )
        )

        transition = item.get("transition", {})
        ttype = transition.get("type", "cut")
        dur = float(transition.get("duration", 0))

        if ttype in ["dip_to_black", "dip_to_white"]:
            current_audio_time += scene_duration + dur
        elif ttype == "crossfade":
            current_audio_time += max(0, scene_duration - dur)
        else:
            current_audio_time += scene_duration

    video = build_video_timeline(video_clips, timeline, width, height)

    if audio_tracks:
        audio = CompositeAudioClip(audio_tracks).with_duration(video.duration)
        video = video.with_audio(audio)

    ensure_dir(output)

    video.write_videofile(
        output,
        fps=fps,
        audio_fps=audio_fps,
        codec="libx264",
        audio_codec="aac",
        preset="medium",
        threads=4,
    )

    print(f"\nDone: {output}")

    if WARNINGS:
        print("\nWarnings:")
        for w in WARNINGS:
            print("-", w)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("python cineyml.py film.yml")
        sys.exit(1)

    render(sys.argv[1])
