"""AK-41 und AK-42 am dekodierten Film und an den getrennten Spuren."""

import json
import subprocess
import wave
from array import array
from pathlib import Path

from material import MaterialCase
from test_audio import magnitude, waveform
from test_render import pixels


class Tracks(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=128, height=72)
        self.put("cineyml.yml", cfg)
        script = self.get("screenplay.yml")
        script["scenes"] = [dict(id=v, title=v) for v in "abcd"]
        self.put("screenplay.yml", script)

        def file(key):
            return "assets/media/" + key

        for color in ("black", "red", "blue"):
            self.picture(self.root / file(color + ".png"), color)
        for key, freq in (("tune", 431), ("voice", 900), ("hit", 1600)):
            self.material(
                self.root / file(key + ".wav"),
                f"sine=frequency={freq}:sample_rate=48000:duration=5",
            )
        self.shots = [dict(id=v, scene=v, source=file("black.png"), duration=1) for v in "abcd"]
        self.shots[1]["events"] = {"flash": 0.2}
        self.event = dict(occurrence="b", id="flash", offset_frames=12)
        self.video = [
            dict(id="left", file=file("red.png"), x=-4, at=0, duration=3, rank=1),
            dict(id="right", file=file("blue.png"), x=4, at=1, duration=4, rank=1),
        ]
        self.music = dict(
            id="score", group="music", clips=[dict(file=file("tune.wav"), duration=5)]
        )
        self.voice = dict(
            id="speech", group="dialogue", clips=[dict(file=file("voice.wav"), at=1, duration=1)]
        )
        self.hit = dict(
            id="strike",
            group="effects",
            clips=[dict(file=file("hit.wav"), event=self.event, duration=0.25)],
        )
        self.tracks = dict(video=self.video, audio=[self.music, self.voice, self.hit])
        self.save()
        self.film = self.root / "output/film.mp4"

    def save(self):
        self.put("timeline.yml", dict(timeline=self.shots, tracks=self.tracks))

    def stems(self, *args):
        return Path(self.cli("audio", "export", *args).strip().split(" · ")[-1])

    def test_layer_order_timing_and_event(self):
        self.assertIn("Überstand", self.cli("validate"))
        self.cli("render")
        colors = pixels(self.film)
        self.assertEqual(len(colors), 300)
        self.assertTrue(all(r > 210 for r in colors[:75:3]))
        self.assertTrue(all(b > 210 for b in colors[77::3]))
        folder = self.stems()
        music = waveform(folder / "track-score.wav")
        reference = waveform(self.root / "assets/media/tune.wav")
        for idx in (1, 2, 3):
            start = idx * 48000 - 20
            for a, b in zip(music[start : start + 48], reference[start : start + 48], strict=True):
                self.assertAlmostEqual(a, b, places=5)

        def first(path):
            return next(
                i for i, v in enumerate(waveform(path / "track-strike.wav")) if abs(v) > 0.001
            )

        self.assertEqual(first(folder), 42 * 1920 + 1)
        self.shots[0]["duration"] = 2.6
        self.video[1]["opacity"] = 0.5
        self.save()
        self.assertEqual(first(self.stems()) - first(folder), 40 * 1920)
        self.cli("render")
        blend = pixels(self.film)
        for r, b in zip(blend[75:225:3], blend[77:225:3], strict=True):
            self.assertTrue(90 < r < 160 and 90 < b < 160, (r, b))
        self.event["offset_frames"] = -5
        self.save()
        self.assertEqual(first(self.stems()), 65 * 1920 + 1)
        del self.shots[1]["events"]
        self.save()
        self.assertIn("flash", self.cli("validate", success=False))

    def test_duck_pan_and_monitor(self):
        self.tracks["groups"] = {
            "music": {"duck": {"threshold": 0.01, "ratio": 10, "attack_ms": 5, "release_ms": 60}}
        }
        self.music["volume"] = [dict(time=0, value=0.5), dict(time=4, value=1)]
        self.hit["pan"] = [dict(time=1.7, value=-1), dict(time=1.9, value=1)]
        self.save()
        self.cli("render", "--animatic", "--solo", "score", "--solo", "dialogue", "--mute", "music")
        samples = waveform(self.film.with_suffix(".animatic.mp4"))
        self.assertLess(magnitude(samples, 0.3, 431), 0.001)
        self.assertGreater(magnitude(samples, 1.3, 900), 0.04)
        folder = self.stems()
        report = json.loads((folder / "mix.json").read_text())
        self.assertEqual(report["channels"], ["L", "R"])
        self.assertEqual(len(report["files"]), 9)
        for name in report["files"]:
            with wave.open(str(folder / name)) as f:
                self.assertEqual(
                    (f.getnframes(), f.getsampwidth(), f.getnchannels()), (192000, 3, 2)
                )
        tune = waveform(folder / "group-music.wav")
        self.assertLess(magnitude(tune, 1.4, 431), 0.016)
        self.assertGreater(magnitude(tune, 3, 431), magnitude(tune, 0.2, 431) * 1.5)
        for name in ("mix", "me", "track-score"):
            samples = waveform(folder / (name + ".wav"))
            self.assertAlmostEqual(
                magnitude(tune, 1.4, 431), magnitude(samples, 1.4, 431), delta=0.003
            )
        raw = array(
            "f",
            subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", folder / "track-strike.wav", "-f", "f32le", "-"]
            ),
        )
        a, b = raw[::2], raw[1::2]
        self.assertGreater(magnitude(a, 1.68, 1600), magnitude(b, 1.68, 1600) * 3)
        self.assertGreater(magnitude(b, 1.88, 1600), magnitude(a, 1.88, 1600) * 3)

    def test_effects_and_errors(self):
        base = (self.stems() / "track-score.wav").read_bytes()
        effects = [
            dict(type="echo"),
            dict(type="reverb"),
            dict(type="compressor", threshold=0.01),
            dict(type="equalizer", hz=431, gain_db=-9),
        ]
        self.tracks["groups"] = {"music": {"effects": effects}}
        for target in effects:
            for fx in effects:
                fx["enabled"] = fx is target
            self.save()
            self.assertNotEqual(base, (self.stems() / "track-score.wav").read_bytes(), target)
        for fx in effects:
            fx["enabled"] = False
        self.save()
        self.assertEqual(base, (self.stems() / "track-score.wav").read_bytes())
        self.assertIn("--animatic", self.cli("render", "--mute", "music", success=False))
        self.cli("render", "--animatic", "--solo", "unknown", success=False)
        self.music["id"] = "strike"
        self.save()
        self.cli("validate", success=False)

    def test_bindings_overhang_approval_and_control(self):
        self.tracks["groups"] = {
            "music": {"duck": {"threshold": 0.01, "ratio": 10, "attack_ms": 5, "release_ms": 60}}
        }
        self.music["clips"][0].update(at=-0.16)
        self.save()
        fast = waveform(self.stems() / "track-score.wav")
        original = waveform(self.root / "assets/media/tune.wav")
        self.assertAlmostEqual(fast[100], original[7780], places=5)
        self.tracks["groups"]["music"]["duck"].update(attack_ms=700, release_ms=3000)
        self.save()
        self.cli("cut", "approve", "main")
        slow = waveform(self.stems() / "track-score.wav")
        self.assertGreater(magnitude(slow, 1.01, 431), magnitude(fast, 1.01, 431) * 2)
        self.assertLess(magnitude(slow, 2.4, 431), magnitude(fast, 2.4, 431) * 0.6)
        self.tracks["groups"]["music"]["duck"].update(ratio=1)
        self.save()
        unity = waveform(self.stems() / "track-score.wav")
        self.assertGreater(magnitude(unity, 1.8, 431), magnitude(slow, 1.8, 431) * 2)
        self.assertEqual(slow, waveform(self.stems("--approved", "main") / "track-score.wav"))
        (self.root / "assets/media/tune.wav").unlink()
        self.assertIn("score", self.cli("cut", "status", "main"))
        self.cli("audio", "export", "--approved", "main", success=False)
        self.assertFalse(any(self.root.glob("output/tmp*")))
