"""AK-35 und AK-36 als reproduzierbare lokale Sichtung mit getrenntem Film."""

import json
import subprocess
import sys
from pathlib import Path

from material import MANIFEST, MaterialCase
from test_audio import magnitude, waveform
from test_render import pixels, streams


class StationTests(MaterialCase):
    def test_from_chapter_one_to_animatic_and_approved_movie(self):
        recipe = Path(__file__).resolve().parents[1] / "example/bahnhof.py"
        self.root = self.base / "Bahnhof"
        setup = subprocess.run(
            [sys.executable, recipe, self.root],
            cwd=self.base,
            check=True,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(setup.stdout.count("Picture pending"), 2)
        doc = self.get()
        doc["render"].update(width=320, height=180, strict=True)
        self.put("cineyml.yml", doc)
        preview = self.root / "output/film.animatic.mp4"
        film = self.root / "output/film.mp4"
        before = (self.root / MANIFEST).read_bytes()
        self.cli("render", success=False)
        self.cli("render", "--animatic")
        self.assertFalse(film.exists())
        self.assertEqual((self.root / MANIFEST).read_bytes(), before)
        video, audio = streams(preview)
        self.assertEqual((video["nb_read_frames"], video["avg_frame_rate"]), ("150", "25/1"))
        self.assertEqual(audio["duration_ts"], 288000)
        samples = waveform(preview)
        self.assertLess(magnitude(samples, 3.34, 660), 0.002)
        self.assertGreater(magnitude(samples, 3.4, 660), 0.08)
        (log,) = preview.parent.glob("film.animatic.mp4.render-*.json")
        report = json.loads(log.read_bytes())
        self.assertEqual([s["id"] for s in report["shots"]], ["shot-wide", "shot-close"])
        self.assertEqual(report["shots"][1]["first_frame"], 75)
        self.assertEqual(report["shots"][1]["picture"]["role"], "preview")
        self.assertEqual(report["shots"][1]["sounds"][0]["role"], "direct")
        for key in ("python", "ffmpeg", "ffprobe", "cineyml"):
            self.assertTrue(report["versions"][key])
        self.assertIn("timeline.yml", report["metadata"])
        initial = pixels(preview)
        for asset in self.get(MANIFEST)["assets"]:
            self.approve(asset["id"], asset["candidates"][0]["id"])
        self.cli("render")
        expected = pixels(film)
        self.assertEqual(initial, expected)
        key = self.register("mara-close", self.picture("ersatz.png", "blue"))
        timeline = self.get("timeline.yml")
        row = timeline["timeline"][1]
        row["preview_candidate"] = key
        self.put("timeline.yml", timeline)
        self.cli("render", "--animatic")
        self.assertNotEqual(pixels(preview)[-15:], expected[-15:])
        self.cli("render")
        self.assertEqual(pixels(film), expected)
        row["preview_candidate"] = "unbekannt"
        self.put("timeline.yml", timeline)
        before = preview.read_bytes()
        self.cli("validate", success=False)
        self.cli("render", "--animatic", success=False)
        self.assertEqual(before, preview.read_bytes())
        self.cli("render")
        before = film.read_bytes()
        path = self.root / self.asset("mara-close")["candidates"][1]["path"]
        path.unlink()
        path.symlink_to(self.base / "ersatz.png")
        self.cli("render", success=False)
        self.assertEqual(before, film.read_bytes())

    def test_camera_jolt_and_gong_start_on_frame_85(self):
        image = self.picture(self.root / "assets/media/images/rot.png")
        sound = self.audio(self.root / "assets/media/sounds/gong.wav", 660)
        doc = self.get()
        doc["render"].update(width=128, height=72)
        self.put("cineyml.yml", doc)

        def entry(name, length):
            return dict(
                id=name,
                scene="bahnhof",
                source=image.relative_to(self.root).as_posix(),
                duration=length,
            )

        a, b = entry("vorplatz", 4), entry("blick", 3)
        a["transition"] = {"type": "crossfade", "duration": 1}
        b["shake"] = {"start": 0.4, "duration": 0.6, "strength": 4, "fps": 25, "seed": 1234}
        b["sfx"] = [{"file": sound.relative_to(self.root).as_posix(), "at": 0.4}]
        self.put("timeline.yml", {"timeline": [a, b]})
        self.cli("render", "--animatic")
        preview = self.root / "output/film.animatic.mp4"
        rows = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                preview,
                "-vf",
                "crop=128:2:0:36,format=gray",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        levels = [min(rows[n : n + 128]) for n in range(0, len(rows), 256)]
        self.assertEqual(len(levels), 150)
        self.assertGreater(min(levels[:85]), 60)
        self.assertLess(levels[85], 59)
        self.assertGreater(min(levels[100:]), 60)
        self.assertGreater(magnitude(waveform(preview), 3.4, 660), 0.08)
