"""AK-43 und AK-44 an tatsächlichen Pixeln, Audiowellen und SRT-Dateien prüfen."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from material import MaterialCase
from test_audio import magnitude, waveform
from test_render import pixels, streams


def raw(path):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            path,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )


def pixel(data, frame, x=4, y=4):
    offset = ((frame * 72 + y) * 128 + x) * 3
    return tuple(data[offset : offset + 3])


def font_file():
    path = Path("usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    return next(
        root / path
        for root in [Path("/"), Path(os.getenv("CYROOT", ".")) / "sysroot"]
        if (root / path).is_file()
    )


class FinishTests(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=128, height=72)
        self.put("cineyml.yml", cfg)
        self.film = self.root / "output/film.mp4"
        self.font = "assets/media/typeset.ttf"
        shutil.copyfile(font_file(), self.root / self.font)
        self.red = "assets/media/red.png"
        self.blue = "assets/media/blue.png"
        self.picture(self.root / self.red, "red")
        self.picture(self.root / self.blue, "blue")
        self.shot = dict(id="a", scene="bahnhof", source=self.red, duration=2)
        self.doc = {"timeline": [self.shot]}
        self.style = {}
        self.doc["finish"] = self.style

    def save(self):
        self.put("timeline.yml", self.doc)

    def render(self, *args):
        self.save()
        self.cli("render", *args)
        return raw(self.film)

    def test_mask_alpha_and_inverse(self):
        name = "assets/media/matte.png"
        self.material(
            self.root / name, "color=black:s=128x72:d=1,drawbox=x=0:y=0:w=64:h=72:c=white:t=fill"
        )
        mask = dict(file=name, softness=1)
        self.doc["tracks"] = dict(
            video=[dict(id="layer", file=self.blue, at=0.4, duration=1, opacity=0.5, mask=mask)]
        )
        data = self.render()
        self.assertGreater(pixel(data, 9)[0], 235)
        self.assertGreater(pixel(data, 15, 100)[0], 235)
        self.assertTrue(100 < pixel(data, 15)[2] < 155, pixel(data, 15))
        mask["invert"] = True
        data = self.render()
        self.assertGreater(pixel(data, 15)[0], 235)
        self.assertTrue(100 < pixel(data, 15, 100)[2] < 155)
        (self.root / name).unlink()
        self.assertIn(name, self.cli("validate", success=False))

    def test_sequence_order_grain_and_lut(self):
        script = self.get("screenplay.yml")
        script["sequences"] = [dict(id=v, title=v) for v in ("before", "after")]
        script["scenes"][0]["sequence"] = "before"
        script["scenes"].append(dict(id="now", title="Jetzt", sequence="after"))
        self.put("screenplay.yml", script)
        self.shot.update(
            color=dict(temperature=6400, contrast=1.1, saturation=1, exposure=0.1),
            transition=dict(type="crossfade", duration=0.4),
        )
        self.doc["timeline"].append(dict(id="b", scene="now", source=self.red, duration=2))
        name = "assets/media/memory.cube"
        (self.root / name).write_text("LUT_3D_SIZE 2\n" + "0 0 1\n" * 8)
        lut = dict(file=name, input="bt709", output="bt709", intensity=1)
        self.style.update(
            sequences=dict(before=dict(lut=lut), after=dict(color=dict(saturation=0))),
            grain=dict(seed=19, strength=6),
        )
        self.style["titles"] = [
            dict(text="TITLE", font=self.font, size=28, color="ffffff", at=0.2, duration=1)
        ]
        data = self.render()
        self.assertEqual(data, self.render())
        self.assertGreater(pixel(data, 2)[2], 215, pixel(data, 2))
        self.assertLess(max(pixel(data, 53)) - min(pixel(data, 53)), 20)
        self.assertTrue(95 < pixel(data, 45)[2] < 215, pixel(data, 45))

        def white(data):
            return sum(min(pixel(data, 15, x, y)) > 220 for x in range(128) for y in range(72))

        self.assertGreater(white(data), 90)
        lut["intensity"] = 0
        alt = self.render()
        self.assertGreater(pixel(alt, 2)[0], 215)
        self.assertGreater(white(alt), 90)
        self.style["grain"]["seed"] = 33
        self.assertNotEqual(alt, self.render())
        lut["input"] = "smpte170m"
        self.save()
        self.assertIn("lut.input", self.cli("validate", success=False))
        lut["input"] = "bt709"
        self.save()
        (self.root / name).unlink()
        self.assertIn(name, self.cli("validate", success=False))

    def movie(self):
        name = "assets/media/tempo.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=128x72:r=25:d=1[r];color=blue:s=128x72:r=25:d=1[b];[r][b]concat=n=2:v=1:a=0",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=880:sample_rate=48000:duration=2",
                "-c:v",
                "ffv1",
                "-c:a",
                "pcm_s16le",
                self.root / name,
            ],
            check=True,
        )
        self.shot.update(source=name, video_audio=True, speed=0.5)

    def test_timing(self):
        self.movie()
        self.shot["events"] = dict(
            src=dict(bind="source", time=1),
            local=dict(bind="shot", time=1),
            globalmark=dict(bind="film", time=0.6),
        )
        self.material(
            self.root / "assets/media/music.wav", "sine=frequency=300:sample_rate=48000:duration=5"
        )
        self.doc["tracks"] = dict(
            audio=[
                dict(
                    id="score",
                    group="music",
                    clips=[dict(file="assets/media/music.wav", duration=4)],
                )
            ]
        )
        data = self.render()
        self.assertEqual(len(data), 100 * 128 * 72 * 3)
        self.assertGreater(pixel(data, 49)[0], 220)
        self.assertGreater(pixel(data, 50)[2], 220)
        samples = waveform(self.film)
        for hz in (440, 300):
            self.assertGreater(magnitude(samples, 2.1, hz), 0.05)

        def events():
            return {
                v["bind"]: v["frame"]
                for v in json.loads(self.cli("cut", "status", "main", "--json"))["shots"][-1][
                    "events"
                ]
            }

        self.assertEqual(events(), dict(source=50, shot=25, film=15))
        self.shot["speed"] = [dict(until=1, rate=0.5), dict(until=2, rate=2)]
        data = self.render()
        self.assertEqual(len(data), 63 * 128 * 72 * 3)
        self.assertGreater(pixel(data, 50)[2], 220)
        self.assertGreater(magnitude(waveform(self.film), 2.2, 1760), 0.05)
        self.doc["timeline"].insert(
            0, dict(id="lead", scene="bahnhof", source=self.red, duration=0.4)
        )
        self.save()
        self.assertEqual(events(), dict(source=60, shot=35, film=15))
        self.doc["timeline"].pop(0)
        self.shot["speed"] = 2
        self.save()
        self.assertIn("local", self.cli("validate", success=False))
        self.shot.pop("events")
        self.assertEqual(len(self.render()), 25 * 128 * 72 * 3)
        self.shot["duration"] = 3
        self.save()
        self.cli("validate", success=False)

    def test_profiles_alpha_and_frozen_files(self):
        self.shot["profile"] = {"file": "source.yml"}
        self.put("source.yml", dict(profile="smpte170m"))
        self.style["output"] = "bt709"
        self.style["titles"] = [dict(text="A", font=self.font, at=0, duration=0.2, size=10)]
        transparent = "assets/media/alpha.png"
        self.material(self.root / transparent, "color=blue@0.5:s=128x72:d=1,format=rgba")
        self.doc["tracks"] = dict(
            video=[dict(id="alpha", file=transparent, duration=1, opacity=0.5)]
        )
        data = self.render()
        r, g, b = pixel(data, 10)
        self.assertTrue(r > 150 and 25 < b < 105, (r, g, b))
        flags = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=color_space,color_transfer,color_primaries",
                "-of",
                "csv=p=0",
                self.film,
            ],
            text=True,
        )
        self.assertEqual(flags.strip(), "bt709,bt709,bt709")
        self.cli("cut", "approve", "main")
        (self.root / "source.yml").unlink()
        self.assertIn("source.yml", self.cli("validate", success=False))
        self.cli("render", "--approved", "main")
        self.assertEqual(raw(self.film.with_suffix(".approved.mp4")), data)
        (self.root / self.font).write_bytes(b"edited")
        self.assertIn(self.font, self.cli("render", "--approved", "main", success=False))
        self.put("source.yml", dict(profile="wrong"))
        self.assertIn("Color profile", self.cli("validate", success=False))

    def test_titles_subtitles(self):
        self.movie()
        self.shot["speed"] = 1
        self.style["subtitles"] = {
            k: [dict(text=t, at=0.2, duration=0.6, size=16, font=self.font)]
            for k, t in [("de", "Der 100% Zug"), ("en", "Train in 5'")]
        }
        self.style["titles"] = [
            dict(
                text="Lead",
                font=self.font,
                size=20,
                at=0,
                duration=0.2,
                fade_in=0.04,
                fade_out=0.04,
            ),
            dict(text="Crew", font=self.font, size=20, at=1, duration=0.8, roll=True),
        ]
        plain = self.render()
        sound = waveform(self.film)

        def line_y(frame):
            return [
                y
                for y in range(72)
                if any(min(pixel(plain, frame, x, y)) > 190 for x in range(128))
            ]

        self.assertTrue(line_y(3))
        self.assertFalse(line_y(6))
        self.assertLess(min(line_y(39)), min(line_y(31)))
        self.assertFalse(line_y(46))
        self.assertGreater(max(pixels(self.film)[3 * 3 + 1 : 3 * 4]), 2)
        for lang, text in (("de", "Der 100% Zug"), ("en", "Train in 5'")):
            srt = Path(self.cli("subtitles", "export", lang).strip().split(" · ")[-1]).read_text()
            self.assertEqual(srt, f"1\n00:00:00,200 --> 00:00:00,800\n{text}\n\n")
            shown = self.render("--subtitles", lang)
            self.assertEqual(streams(self.film)[0]["nb_read_frames"], "50")
            self.assertEqual(sound, waveform(self.film))
            self.assertNotEqual(plain, shown)
            self.assertGreater(
                sum(min(pixel(shown, 10, x, y)) > 190 for x in range(128) for y in range(72)), 30
            )
            self.assertLess(min(pixel(shown, 47)), 20)
        self.assertEqual(plain, self.render())
        self.cli("render", "--subtitles", "fr", success=False)
        self.style["subtitles"]["en"][0]["at"] = 1.9
        self.save()
        self.assertIn("en[0]", self.cli("validate", success=False))
        (self.root / self.font).unlink()
        self.assertIn(self.font, self.cli("validate", success=False))
