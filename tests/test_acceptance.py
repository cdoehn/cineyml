"""Abnahme des lokalen Projekts mit reproduzierbaren Bild- und Tonrezepten."""

import json
import os
import subprocess
from unittest.mock import patch

from material import MANIFEST, MaterialCase
from test_audio import magnitude, waveform
from test_render import pixels, streams

from cineyml.generation.engine import Engine
from cineyml.project.loader import open_project


class OfflineFilm(MaterialCase):
    def test_new_take_in_film_and_next_request(self):
        """1.1-13. Ein 1.0-Projekt übernimmt erst nach Freigabe den neuen Take."""
        settings = self.get()
        settings["render"].update(width=128, height=72)
        self.put("cineyml.yml", settings)
        first = self.material("rot.png", "color=red:s=640x360:d=0.1")
        second = self.material("blau.png", "color=blue:s=640x360:d=0.1")
        old = self.register("ort", first)
        self.approve("ort", old)
        self.scene({"asset": "ort"}, duration=1)
        movie = self.root / "output/film.mp4"
        self.cli("render")
        original = pixels(movie)
        self.assertGreater(original[0], 200)
        settings["files"]["generation"] = "generation.yml"
        self.put("cineyml.yml", settings)
        route = dict(
            adapter="kling",
            account="studio",
            model="kling-3.0-omni",
            pricing={"maximum": 3, "currency": "EUR"},
        )
        job = dict(
            id="new", operation="image.generate", candidate_count=1, target_asset="ort", prompt="p"
        )
        self.put(
            "generation.yml",
            dict(
                budget={"EUR": 3},
                profiles={"default": {"routes": {"image.generate": route}}},
                prompts=[dict(id="p", text="Bahnhof", type="image")],
                jobs=[
                    job,
                    job
                    | dict(
                        id="next",
                        target_asset="blick",
                        inputs=[dict(asset="ort", role="reference_image")],
                    ),
                ],
            ),
        )
        engine = Engine(open_project(str(self.root)))
        secret = {"CINEYML_KLING_STUDIO_TOKEN": "sample-key"}
        replies = [
            {"id": "task", "status": "submitted"},
            [{"id": "task", "status": "processing"}],
            [
                {
                    "id": "task",
                    "status": "succeeded",
                    "outputs": [{"id": "n", "url": "https://host.klingai.com/i"}],
                    "billing": [{"charge_type": "cash", "amount": "2.2", "currency": "EUR"}],
                }
            ],
        ]
        with (
            patch.dict(os.environ, secret),
            patch(
                "cineyml.generation.transport.api",
                side_effect=[
                    (json.dumps(dict(code=0, data=item)).encode(), {}) for item in replies
                ],
            ) as api,
            patch("cineyml.generation.transport.download", return_value=second.read_bytes()),
        ):
            run = engine.generate("new")
            self.assertEqual(engine.costs()["totals"]["EUR"]["reserved"], "3")
            done = engine.resume(run["id"])
            self.assertEqual(done["status"], "completed")
            self.assertEqual(api.call_count, 3)
            new = done["candidates"][0]
            self.choose("ort", new)
            self.assertEqual(engine.preview("next")["resolved_inputs"][0]["candidate"], old)
        self.cli("render")
        self.assertEqual(pixels(movie), original)
        self.cli("asset", "approve", "ort")
        self.cli("render")
        self.assertGreater(pixels(movie)[2], 200)
        with patch.dict(os.environ, secret):
            preview = engine.preview("next")
        self.assertEqual(preview["resolved_inputs"][0]["candidate"], new)
        self.assertEqual(preview["budget"]["project"]["remaining"], "0.8")
        self.assertFalse(preview["budget"]["allowed"])
        self.assertEqual([c["id"] for c in self.asset("ort")["candidates"]], [old, new])
        self.assertEqual(json.loads(self.cli("run", "costs", "--json")), engine.costs())
        self.cli("validate", "--full")

    def test_move_three_scenes_and_swap_alternate_take(self):
        """AK-30 misst die neuen Nachbarn in der fertigen Bildfolge."""
        self.put(
            "screenplay.yml",
            {"screenplay": {}, "characters": [], "scenes": [{"id": s, "title": s} for s in "ABC"]},
        )
        refs = []
        for scene, color in zip("ABC", ("red", "lime", "blue"), strict=True):
            image = f"assets/media/images/{scene}.png"
            self.picture(self.root / image, color)
            parts = []
            for ident in ("99", "01"):
                name = f"timeline/{scene}/{ident}.yml"
                row = dict(id=f"{scene}-{ident}", scene=scene, source=image, duration=1)
                if scene == "A" and ident == "01":
                    row["transition"] = {"type": "crossfade", "duration": 0.4}
                self.put(name, {"timeline": [row]})
                parts.append({"include": name})
            folder = f"timeline/{scene}/index.yml"
            self.put(folder, {"timeline": parts})
            refs.append({"include": folder})
        a, b, c = refs
        self.put("timeline.yml", {"timeline": [a, b, c]})
        self.cli("render")
        first = pixels(self.film)
        self.assertEqual(len(first), 140 * 3)
        self.assertGreater(first[45 * 3 + 1], 90)
        self.assertLess(first[45 * 3 + 2], 25)
        self.put("timeline.yml", {"timeline": [a, c, b]})
        self.cli("render")
        reordered = pixels(self.film)
        self.assertGreater(reordered[45 * 3 + 2], 90)
        self.assertLess(reordered[45 * 3 + 1], 25)
        self.assertGreater(reordered[-2], 210)
        alt = "timeline/C/kurz.yml"
        row = dict(id="kurz", scene="C", duration=0.6, source="assets/media/images/C.png")
        self.put(alt, {"timeline": [row]})
        self.put("timeline.yml", {"timeline": [a, {"include": alt}, b]})
        self.cli("render")
        self.assertEqual(len(pixels(self.film)), 105 * 3)
        previous = self.film.read_bytes()
        row["duration"] = 0.2
        self.put(alt, {"timeline": [row]})
        error = self.cli("render", success=False)
        for name in ("timeline/A/01.yml", alt, "A-01", "kurz"):
            self.assertIn(name, error)
        self.assertEqual(previous, self.film.read_bytes())

    def test_video_containers_and_direct_project_paths(self):
        """AK-33 prüft alle unterstützten Videocontainer mit echtem Inhalt."""
        for ext, codec in (
            ("mp4", "libx264"),
            ("mov", "libx264"),
            ("mkv", "libx264"),
            ("avi", "mpeg4"),
            ("webm", "libvpx-vp9"),
        ):
            with self.subTest(ext=ext):
                path = self.root / f"assets/media/videos/Clip mit Leerzeichen.{ext}"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-nostdin",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=c=red:size=96x64:rate=25:duration=1",
                        "-c:v",
                        codec,
                        path,
                    ],
                    check=True,
                )
                self.scene(path.relative_to(self.root).as_posix(), start=0.2, end=0.6)
                self.cli("validate")
                self.cli("render")
                self.assertEqual(streams(self.film)[0]["nb_read_frames"], "10")
                self.assertGreater(min(pixels(self.film)[::3]), 190)

    def test_full_verification_and_replacement_of_damaged_active_asset(self):
        key = self.register("ort", self.picture())
        self.approve("ort", key)
        self.scene({"asset": "ort"}, duration=1)
        self.cli("render")
        previous = self.film.read_bytes()
        original = self.asset("ort")["candidates"][0]
        path = self.root / original["path"]
        path.write_bytes(self.picture("changed.png", "lime").read_bytes())
        for strict in (True, False):
            settings = self.get()
            settings["render"]["strict"] = strict
            self.put("cineyml.yml", settings)
            self.assertIn("SHA-256", self.cli("render", success=False))
            self.assertEqual(previous, self.film.read_bytes())
        replacement = self.register("ort", path)
        self.approve("ort", replacement)
        self.cli("render")
        self.assertGreater(pixels(self.film)[1], 190)
        self.assertIn(key, self.cli("validate", "--full", success=False))
        self.assertEqual(self.asset("ort")["candidates"][0], original)

    def setUp(self):
        super().setUp()
        settings = self.get()
        settings["render"].update(width=160, height=90, strict=True)
        self.put("cineyml.yml", settings)
        self.film = self.root / "output/film.mp4"

    def test_complete_movie_and_recut(self):
        """AK-31 mit beiden Ausgabearten, Dialog, Mediendaten und Git."""
        script = self.get("screenplay.yml")
        script["screenplay"] = {"logline": "Eine Reisende erreicht den letzten Zug."}
        script["characters"] = [{"id": "mara", "name": "Mara", "voice": "ruhig"}]
        script["scenes"][0]["content"] = [
            {"type": "dialogue", "id": "ruf", "character": "mara", "text": "Halt!"},
            {"type": "dialogue", "id": "stumm", "character": "mara", "text": "Warte."},
        ]
        script["scenes"].append({"id": "abfahrt", "title": "Der Zug rollt an"})
        self.put("screenplay.yml", script)
        inputs = {
            "ort": self.picture("platz.png", "blue"),
            "blick": self.picture("blick.webp", "lime"),
            "zug": self.video("takes/zug.mp4"),
            "mara": self.audio("ruf.wav", 440),
            "gong": self.audio("signal.wav", 880),
        }
        for name, path in inputs.items():
            self.approve(name, self.register(name, path))
        self.put(
            "timeline/platz/teil.yml",
            {
                "timeline": [
                    dict(
                        id="platz",
                        scene="bahnhof",
                        source={"asset": "ort"},
                        duration=1,
                        sfx=[dict(asset="mara", dialogue="ruf", at=0.5)],
                    ),
                    dict(id="mara", scene="bahnhof", source={"asset": "blick"}, duration=1),
                ]
            },
        )
        self.put(
            "timeline/zug/teil.yml",
            {
                "timeline": [
                    dict(
                        id="zug",
                        scene="abfahrt",
                        source={"asset": "zug"},
                        sfx=[dict(asset="gong", at=0.2)],
                    )
                ]
            },
        )
        for scene in ("platz", "zug"):
            self.put(
                f"timeline/{scene}/index.yml",
                {"timeline": [{"include": f"timeline/{scene}/teil.yml"}]},
            )
        indexes = [{"include": f"timeline/{name}/index.yml"} for name in ("platz", "zug")]
        self.put("timeline.yml", {"timeline": indexes})
        self.cli("validate", "--full")
        self.git("add", "-A")
        indexed = self.git("ls-files").splitlines()
        self.assertIn("timeline/platz/teil.yml", indexed)
        self.assertIn("timeline/zug/index.yml", indexed)
        self.assertIn(MANIFEST, indexed)
        self.assertTrue(all(path == ".gitignore" or path.endswith(".yml") for path in indexed))
        self.cli("render")
        self.cli("render", "--animatic")
        self.assertEqual(pixels(self.film), pixels(self.root / "output/film.animatic.mp4"))
        video, audio = streams(self.film)
        self.assertEqual(video["nb_read_frames"], "75")
        self.assertEqual(audio["duration_ts"], 144000)
        frames = pixels(self.film)
        self.assertGreater(frames[2], 200)
        self.assertGreater(frames[25 * 3 + 1], 200)
        self.assertGreater(frames[50 * 3], 200)
        signal = waveform(self.film)
        self.assertLess(magnitude(signal, 0.3, 440), 0.001)
        self.assertGreater(magnitude(signal, 0.5, 440), 0.08)
        self.assertGreater(magnitude(signal, 2.2, 880), 0.08)
        (log,) = self.film.parent.glob("film.mp4.render-*.json")
        report = json.loads(log.read_bytes())
        self.assertEqual(
            report["shots"][2]["includes"], ["timeline/zug/index.yml", "timeline/zug/teil.yml"]
        )
        self.assertEqual(len(report["metadata"]["timeline/zug/teil.yml"]), 64)
        self.assertEqual([s["id"] for s in report["shots"]], ["platz", "mara", "zug"])
        self.assertTrue(all(s["picture"]["role"] == "approved" for s in report["shots"]))
        self.put("timeline.yml", {"timeline": indexes[::-1]})
        self.cli("render")
        frames = pixels(self.film)
        self.assertGreater(frames[0], 200)
        self.assertGreater(frames[25 * 3 + 2], 200)
        self.assertGreater(frames[50 * 3 + 1], 200)
        signal = waveform(self.film)
        self.assertGreater(magnitude(signal, 0.2, 880), 0.08)
        self.assertGreater(magnitude(signal, 1.5, 440), 0.08)
        self.assertLess(magnitude(signal, 0.5, 440), 0.001)
        self.cli("validate", "--full")
        data = self.get("timeline/platz/teil.yml")
        data["timeline"][0]["sfx"] = []
        self.put("timeline/platz/teil.yml", data)
        self.cli("render")
        self.assertLess(magnitude(waveform(self.film), 1.5, 440), 0.001)
        data["timeline"][0]["skip_time"] = 1
        self.put("timeline/platz/teil.yml", data)
        self.assertIn("skip_time", self.cli("validate", success=False))
        self.cli("render", success=False)

    def test_switch_video_sound_and_image_only_after_approval(self):
        """AK-06, AK-10 und AK-16 vergleichen auch die resultierenden Streams."""
        a = self.video("takes/rot.mp4")
        b = self.base / "blau.webm"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=64x64:r=25:d=1",
                "-c:v",
                "libvpx-vp9",
                b,
            ],
            check=True,
        )
        choices = {}
        for name, pair in (
            ("ort", [self.picture("eins.png", "red"), self.picture("zwei.jpg", "blue")]),
            ("zug", [a, b]),
            ("gong", [self.audio("tief.wav", 440), self.audio("hoch.wav", 880)]),
        ):
            choices[name] = [self.register(name, path) for path in pair]
            self.choose(name, choices[name][0])
        self.put(
            "timeline.yml",
            {
                "timeline": [
                    dict(
                        id="bild",
                        scene="bahnhof",
                        source={"asset": "ort"},
                        duration=1,
                        sfx=[{"asset": "gong"}],
                    ),
                    dict(id="film", scene="bahnhof", source={"asset": "zug"}, duration=1),
                ]
            },
        )
        self.assertIn("not approved", self.cli("render", success=False))
        data = self.get()
        data["render"]["strict"] = False
        self.put("cineyml.yml", data)
        result = subprocess.run(
            ["cineyml", "render"], cwd=self.root, capture_output=True, text=True, check=True
        )
        self.assertIn("has no effect", result.stderr)
        self.assertLess(max(pixels(self.film)), 10)
        self.assertLess(max(map(abs, waveform(self.film))), 0.001)
        for index in (0, 1, 0):
            for name, pair in choices.items():
                self.choose(name, pair[index])
            prior = self.film.read_bytes()
            self.cli("render")
            self.assertEqual(prior, self.film.read_bytes())
            for name in choices:
                self.cli("asset", "approve", name)
            self.cli("render")
            frames = pixels(self.film)
            self.assertGreater(frames[index * 2], 180)
            self.assertGreater(frames[25 * 3 + index * 2], 180)
            self.assertGreater(magnitude(waveform(self.film), 0.05, 440 * (index + 1)), 0.08)
            self.assertTrue(all(len(self.asset(name)["candidates"]) == 2 for name in choices))
