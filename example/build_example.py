#!/usr/bin/env python3
import math
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from moviepy import ImageSequenceClip


ROOT = Path(__file__).resolve().parent
IMG_DIR = ROOT / "assets" / "images"
AUD_DIR = ROOT / "assets" / "audio"
VID_DIR = ROOT / "assets" / "videos"

W, H = 1920, 1080
FPS = 25
SR = 44100


def ensure_dirs():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    AUD_DIR.mkdir(parents=True, exist_ok=True)
    VID_DIR.mkdir(parents=True, exist_ok=True)


def save_wav(path, samples, sr=SR):
    samples = np.clip(samples, -1.0, 1.0)
    pcm = (samples * 32767).astype(np.int16)

    with wave.open(str(path), "w") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())


def noise(duration, volume=0.2):
    n = int(duration * SR)
    return np.random.uniform(-1, 1, n) * volume


def sine(duration, freq, volume=0.2):
    t = np.linspace(0, duration, int(duration * SR), endpoint=False)
    return np.sin(2 * np.pi * freq * t) * volume


def fade(samples, fade_in=0.05, fade_out=0.05):
    result = samples.copy()
    fi = int(fade_in * SR)
    fo = int(fade_out * SR)

    if fi > 0:
        result[:fi] *= np.linspace(0, 1, fi)

    if fo > 0:
        result[-fo:] *= np.linspace(1, 0, fo)

    return result


def make_ambience():
    s = noise(8, 0.05)
    s += sine(8, 90, 0.015)
    s += sine(8, 180, 0.01)
    save_wav(AUD_DIR / "ambience.wav", fade(s, 1.0, 1.0))


def make_wind():
    s = noise(6, 0.04)
    wave_mod = sine(6, 0.3, 0.5) + 0.5
    s *= wave_mod
    save_wav(AUD_DIR / "wind.wav", fade(s, 0.5, 1.0))


def make_step():
    duration = 1.0
    s = np.zeros(int(duration * SR))

    for start in [0.15, 0.55]:
        idx = int(start * SR)
        length = int(0.12 * SR)
        thump = noise(0.12, 0.35)
        thump *= np.exp(-np.linspace(0, 5, length))
        s[idx:idx + length] += thump

    save_wav(AUD_DIR / "step.wav", fade(s, 0.02, 0.1))


def make_hit():
    s = noise(0.7, 0.5)
    s *= np.exp(-np.linspace(0, 8, len(s)))
    s += sine(0.7, 70, 0.25) * np.exp(-np.linspace(0, 6, len(s)))
    save_wav(AUD_DIR / "hit.wav", fade(s, 0.005, 0.3))


def make_next_scene_sound():
    s = sine(3, 220, 0.08)
    s += sine(3, 440, 0.04)
    s += noise(3, 0.015)
    save_wav(AUD_DIR / "next_scene_sound.wav", fade(s, 1.0, 1.0))


def sky(draw):
    for y in range(H):
        r = int(20 + 50 * y / H)
        g = int(40 + 70 * y / H)
        b = int(80 + 80 * y / H)
        draw.line((0, y, W, y), fill=(r, g, b))


def make_scene_01():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    sky(d)

    d.rectangle((0, 720, W, H), fill=(42, 52, 46))

    for x in range(100, W, 220):
        d.rectangle((x, 350, x + 120, 720), fill=(70, 74, 72))
        d.rectangle((x + 20, 390, x + 50, 430), fill=(25, 30, 35))
        d.rectangle((x + 70, 460, x + 100, 500), fill=(25, 30, 35))

    d.ellipse((860, 520, 1060, 720), fill=(180, 155, 80))
    d.text((60, 60), "CineYML Demo Scene 1", fill=(255, 255, 255))
    img.save(IMG_DIR / "scene_01.png")


def make_scene_03():
    img = Image.new("RGB", (W, H), (18, 22, 28))
    d = ImageDraw.Draw(img)

    for i in range(40):
        x = int(i * W / 40)
        d.line((x, 0, W // 2, H), fill=(45, 55, 70))

    d.rectangle((0, 720, W, H), fill=(35, 35, 38))
    d.ellipse((760, 300, 1160, 700), outline=(120, 160, 220), width=8)
    d.text((60, 60), "CineYML Demo Scene 3", fill=(255, 255, 255))
    img.save(IMG_DIR / "scene_03.png")


def make_scene_04():
    img = Image.new("RGB", (W, H), (230, 230, 220))
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, H), fill=(210, 220, 230))
    d.polygon([(0, 780), (500, 520), (1000, 780)], fill=(90, 110, 120))
    d.polygon([(700, 800), (1300, 420), (W, 820)], fill=(70, 90, 105))
    d.rectangle((0, 820, W, H), fill=(45, 70, 60))
    d.text((60, 60), "CineYML Demo Scene 4", fill=(30, 30, 30))
    img.save(IMG_DIR / "scene_04.png")


def make_demo_video():
    frames = []
    duration = 8
    count = duration * FPS

    for i in range(count):
        t = i / count
        img = Image.new("RGB", (W, H), (10, 15, 25))
        d = ImageDraw.Draw(img)

        sky(d)
        d.rectangle((0, 760, W, H), fill=(28, 35, 38))

        x = int(200 + t * 1400)
        y = int(520 + math.sin(t * math.pi * 4) * 80)

        d.ellipse((x - 70, y - 70, x + 70, y + 70), fill=(230, 180, 70))
        d.line((x, y, x - 300, y + 160), fill=(230, 180, 70), width=5)

        d.text((60, 60), "CineYML Demo Video", fill=(255, 255, 255))

        frames.append(np.array(img))

    clip = ImageSequenceClip(frames, fps=FPS)
    clip.write_videofile(
        str(VID_DIR / "demo_video.mp4"),
        fps=FPS,
        codec="libx264",
        audio=False,
        preset="medium",
    )


def main():
    ensure_dirs()

    make_scene_01()
    make_scene_03()
    make_scene_04()

    make_ambience()
    make_step()
    make_hit()
    make_wind()
    make_next_scene_sound()

    make_demo_video()

    print("Example assets generated:")
    print(f"  {IMG_DIR}")
    print(f"  {AUD_DIR}")
    print(f"  {VID_DIR}")


if __name__ == "__main__":
    main()