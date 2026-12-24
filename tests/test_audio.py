"""AK-29 und AK-55 am decodierten Ausgangssignal messen."""

import math
import subprocess
from array import array

from material import MaterialCase
from test_render import streams


def waveform(film):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            film,
            "-vn",
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-",
        ]
    )
    return array("f", data)


def magnitude(samples, start, frequency):
    first = round(start * 48000)
    window = samples[first : first + 2400]
    omega = 2 * math.pi * frequency / 48000
    return (
        2
        * math.hypot(
            sum(v * math.sin(omega * i) for i, v in enumerate(window)),
            sum(v * math.cos(omega * i) for i, v in enumerate(window)),
        )
        / len(window)
    )


class SoundTests(MaterialCase):
    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["render"].update(width=128, height=72)
        self.put("cineyml.yml", settings)
        self.film = self.root / "output/film.mp4"
        self.ref = "assets/media/images/rot.png"
        self.picture(self.root / self.ref)
        self.low = "assets/media/sounds/low.wav"
        self.high = "assets/media/sounds/high.wav"
        self.audio(self.root / self.low, 440)
        self.material(self.root / self.high, "sine=frequency=880:sample_rate=44100:duration=2")

    def render(self):
        self.cli("render")
        return waveform(self.film)

    def test_silence_and_short_loop(self):
        self.scene(self.ref, duration=6)
        self.assertLess(max(map(abs, self.render())), 0.0001)
        audio = streams(self.film)[1]
        self.assertEqual((audio["time_base"], audio["duration_ts"]), ("1/48000", 288000))
        self.scene(
            self.ref,
            duration=6,
            ambience=[dict(file=self.low, loop=True, volume=0.5)],
            l_cut={"duration": 3},
        )
        self.assertGreater(magnitude(self.render(), 5.9, 440), 0.025)
        self.assertEqual(streams(self.film)[1]["duration_ts"], 288000)

    def test_dialogue_and_music_at_half_second(self):
        doc = self.get("screenplay.yml")
        doc["characters"] = [{"id": "anna", "name": "Anna", "voice": "hell"}]
        doc["scenes"][0]["content"] = [
            {"type": "dialogue", "text": "Halt!", "character": "anna", "id": "ruf"}
        ]
        self.put("screenplay.yml", doc)
        for name, path in (("mara", self.low), ("musik", self.high)):
            self.approve(name, self.register(name, self.root / path))
        self.scene(
            self.ref,
            duration=2,
            sfx=[
                {"asset": "mara", "dialogue": "ruf", "at": 0.5},
                {"asset": "musik", "volume": 0.5, "at": 0.5},
            ],
        )
        data = self.render()
        for hz in (440, 880):
            self.assertLess(magnitude(data, 0.4, hz), 0.001)
            self.assertGreater(magnitude(data, 0.5, hz), 0.03)
        self.assertLess(magnitude(data, 1.0, 440), 0.001)
        self.assertGreater(magnitude(data, 1.0, 880), 0.03)
        self.scene(self.ref, duration=1, sfx=[{"asset": "musik", "dialogue": "ruf"}])
        self.assertIn("speech", self.cli("validate", success=False))

    def test_sound_overlap_follows_cross_file_picture_edit(self):
        a = dict(
            id="a",
            scene="bahnhof",
            source=self.ref,
            duration=4,
            ambience=[{"file": self.low, "loop": True}],
            transition={"type": "crossfade", "duration": 1},
            audio_transition={"type": "crossfade", "duration": 1},
        )
        b = dict(
            id="b",
            scene="bahnhof",
            source=self.ref,
            duration=3,
            ambience=[{"file": self.high, "loop": True}],
        )
        self.put("timeline.yml", {"timeline": [a, b]})
        expected = self.render()
        self.put("timeline/99.yml", {"timeline": [a]})
        self.put("timeline/01.yml", {"timeline": [b]})
        self.put(
            "timeline.yml",
            {"timeline": [{"include": "timeline/99.yml"}, {"include": "timeline/01.yml"}]},
        )
        samples = self.render()
        self.assertEqual(samples, expected)
        self.assertEqual(streams(self.film)[1]["duration_ts"], 288000)
        for hz, early, late in ((440, 2.9, 4.1), (880, 4.1, 2.9)):
            level = magnitude(samples, early, hz)
            self.assertGreater(level, 0.08)
            self.assertLess(magnitude(samples, late, hz), 0.002)
            self.assertAlmostEqual(magnitude(samples, 3.475, hz) / level, 0.5, delta=0.07)
        self.assertGreater(magnitude(samples, 5.8, 880), 0.08)
        del a["transition"]
        self.put("timeline/99.yml", {"timeline": [a]})
        self.assertIn("pre-roll", self.cli("validate", success=False))
        self.cli("render", success=False)
        b["j_cut"] = {"file": self.high, "before": 1}
        self.put("timeline/01.yml", {"timeline": [b]})
        samples = self.render()
        self.assertEqual(streams(self.film)[1]["duration_ts"], 336000)
        self.assertGreater(magnitude(samples, 3.6, 880), 0.05)
        self.assertLess(magnitude(samples, 2.9, 880), 0.001)

    def test_video_audio_only_on_explicit_request(self):
        path = self.root / "assets/media/videos/zug.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=size=64x64:duration=2",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=880:sample_rate=48000:duration=1",
                "-af",
                "adelay=1000:all=1",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                path,
            ],
            check=True,
        )
        args = {"source": "assets/media/videos/zug.mp4", "start": 0.5, "end": 1.5}
        self.scene(**args)
        self.assertLess(max(map(abs, self.render())), 0.001)
        self.scene(**args, video_audio=True)
        samples = self.render()
        self.assertLess(magnitude(samples, 0.35, 880), 0.001)
        self.assertGreater(magnitude(samples, 0.55, 880), 0.08)
