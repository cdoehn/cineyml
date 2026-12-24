"""AK-37 und AK-38 mit aufgelösten Referenzen und dekodierten Filmspuren."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from material import MANIFEST, MaterialCase
from test_audio import magnitude, waveform
from test_render import streams

from cineyml.generation.engine import Engine
from cineyml.project.loader import open_project
from cineyml.sources import resolve_clips


def scan(film, width, height):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            film,
            "-vf",
            f"scale={width}:{height},crop={width}:2:0:{height // 2},format=gray",
            "-f",
            "rawvideo",
            "-",
        ]
    )


class DirectionTests(MaterialCase):
    def setUp(self):
        super().setUp()
        config = self.get()
        config["files"]["bible"] = "bible/index.yml"
        config["render"].update(width=256, height=144)
        self.put("cineyml.yml", config)
        self.state = {
            "clothing": "Mantel",
            "injuries": "Schramme",
            "voice": "Rau",
            "props": "Koffer",
        }
        self.bible = {
            "entries": [
                {
                    "id": "mara",
                    "kind": "character",
                    "description": "Mara",
                    "states": {"jetzt": self.state},
                }
            ],
            "states": {"mara": "jetzt"},
        }
        self.save()
        self.scene({"asset": "blick"}, duration=1)

    def save(self):
        self.put("bible/index.yml", self.bible)

    def test_entries_style_and_explicit_job_input(self):
        cid = self.register("ort", self.material("ort.png", "color=red:s=640x360:d=0.1"))
        self.approve("ort", cid)
        self.state["references"] = [dict(asset="ort", kind="image")]
        for kind in ("costume", "prop", "vehicle", "location"):
            self.bible["entries"].append(
                dict(
                    id=kind,
                    kind=kind,
                    description="Damals",
                    states={"alt": {"description": "1930"}},
                )
            )
            self.bible["states"][kind] = "alt"
        self.save()
        config = self.get()
        config["files"]["generation"] = "generation.yml"
        self.put("cineyml.yml", config)
        route = dict(
            adapter="kling",
            account="studio",
            model="kling-3.0-omni",
            pricing={"maximum": 3, "currency": "EUR"},
        )
        self.put(
            "generation.yml",
            dict(
                budget={"EUR": 3},
                profiles={"default": {"routes": {"image.generate": route}}},
                prompts=[dict(id="p", text="Bahnhof", type="image")],
                jobs=[
                    dict(
                        id="neu",
                        operation="image.generate",
                        candidate_count=1,
                        target_asset="blick",
                        prompt="p",
                        inputs=[dict(asset="ort", role="reference_image")],
                    )
                ],
            ),
        )
        orders = (self.root / "generation.yml").read_bytes()
        self.cli("validate", "--full")
        row = json.loads(self.cli("storyboard", "--json"))["shots"][0]
        self.assertEqual(len(row["states"]), 5)
        for key in ("props", "clothing", "voice", "injuries"):
            self.assertEqual(row["states"]["mara"][key], self.state[key])
        self.assertEqual(row["states"]["mara"]["references"][0]["candidate"], cid)
        with patch.dict(os.environ, {"CINEYML_KLING_STUDIO_TOKEN": "sample-key"}):
            plan = Engine(open_project(str(self.root))).preview("neu")
        self.assertEqual(plan["resolved_inputs"][0]["candidate"], cid)
        self.assertEqual((self.root / "generation.yml").read_bytes(), orders)
        self.assertFalse((self.root / "generation-runs").exists())

    def test_regie_scopes_and_notes_do_not_move_camera(self):
        self.bible.update(
            visual_style={"description": "Blau"}, sound_style={"description": "Leise"}
        )
        self.save()
        script = self.get("screenplay.yml")
        script["scenes"][0].update(visual_style={"description": "Grau"})
        self.put("screenplay.yml", script)
        path = "assets/media/images/a.png"
        self.picture(self.root / path)
        self.scene(path, duration=1)
        self.cli("render")
        film = self.root / "output/film.mp4"
        before = scan(film, 256, 144)
        self.assertIn("Grau", self.cli("storyboard"))
        self.scene(
            path,
            duration=1,
            visual_style={"description": "Grün"},
            direction={"camera": "100 Pixel nach rechts fahren"},
        )
        row = json.loads(self.cli("storyboard", "--json"))["shots"][0]
        self.assertEqual(row["styles"]["visual_style"]["description"], "Grün")
        self.assertEqual(row["styles"]["sound_style"]["description"], "Leise")
        self.cli("render")
        self.assertEqual(scan(film, 256, 144), before)

    def test_bad_states_references_and_paths_even_when_unused(self):
        ref = dict(asset="ort", kind="image")
        self.bible["entries"][0]["states"]["alt"] = {"references": [ref]}
        self.save()
        self.assertIn("not approved", self.cli("validate", success=False))
        self.approve("ort", self.register("ort", self.picture()))
        self.cli("validate")
        self.bible["sound_style"] = {"description": "Hell", "references": [ref]}
        self.save()
        self.assertIn("Media type", self.cli("validate", success=False))
        del self.bible["sound_style"]
        ref["kind"] = "video"
        self.save()
        self.assertIn("Media type", self.cli("validate", success=False))
        ref["asset"] = "fehlt"
        self.save()
        self.assertIn("reference", self.cli("storyboard", success=False))
        self.bible["entries"] = ["../fremd.yml"]
        self.save()
        self.cli("validate", success=False)
        self.bible["entries"] = []
        self.save()
        self.assertIn("bible ID", self.cli("validate", success=False))

    def test_offline_board_escapes_text_and_marks_gaps(self):
        self.scene(
            {"asset": "blick"}, description="<script>alert(1)</script>", sfx=[dict(asset="gong")]
        )
        self.cli("storyboard", "--html")
        path = self.root / "output/film.storyboard.html"
        html = path.read_text()
        for text in ("Picture pending", "Audio pending", "&lt;script&gt;"):
            self.assertIn(text, html)
        self.assertNotIn("<script>", html)
        self.scene("assets/media/videos/zug.mp4", start=0.2, end=0.6)
        self.video("assets/media/videos/zug.mp4")
        self.cli("storyboard", "--html")
        self.assertIn("data:image/jpeg;base64,", path.read_text())
        self.cli("storyboard", "--shot", "x", success=False)
        path.write_text("fremd")
        self.cli("storyboard", "--html", success=False)
        self.assertEqual(path.read_text(), "fremd")
        path.unlink()
        path.symlink_to(self.base / "fremd")
        self.cli("storyboard", "--html", success=False)
        self.assertFalse((self.base / "fremd").exists())

    def test_music_sound_and_voice_drafts_are_preview_only(self):
        tracks = []
        for i, name in enumerate(("musik", "mara", "gong")):
            key = self.register(name, self.audio(f"{name}.wav", 300 + 110 * i))
            tracks.append(dict(asset=name, preview_candidate=key))
        self.scene({"asset": "blick"}, ambience=tracks[:1], sfx=tracks[1:2], j_cut=tracks[2])
        self.cli("validate")
        for purpose, status in [("animatic", "preview"), ("film", "silent")]:
            clips, _, _ = resolve_clips(open_project(str(self.root)), purpose)
            self.assertEqual([s.source.status for s in clips[0].sounds], [status] * 3)
        tracks[0]["preview_candidate"] = tracks[1]["preview_candidate"]
        self.scene({"asset": "blick"}, sfx=tracks)
        self.assertIn("Candidate", self.cli("validate", success=False))

    def test_scale_shift_and_ranges(self):
        path = "assets/media/images/rot.png"
        self.picture(self.root / path)
        self.scene(path, duration=1, motion={"keyframes": [{"time": 0, "x": 100}]})
        self.cli("render")
        self.cli("render", "--range", "0.2", "0.6", "--scale", "0.5")
        for name, width, count, expected in [
            ("film.mp4", 256, 25, 100),
            ("film.section.small.mp4", 128, 10, 50),
        ]:
            data = scan(self.root / "output" / name, width, width * 9 // 16)
            edges = [
                next(i for i, v in enumerate(data[j : j + width]) if v > 32)
                for j in range(0, len(data), width * 2)
            ]
            self.assertEqual(edges, [expected] * count)
        for args in [
            ("--shot", "x"),
            ("--scale", "1.1"),
            ("--scale", "0.11"),
            ("--scale", "0"),
            ("--range", "0.1", "0.101"),
            ("--range", "0", "2"),
            ("--range", "-1", "1"),
            ("--passage", "1"),
            ("--scene", "x"),
            ("--scene", "bahnhof", "--passage", "2"),
            ("--sequence", "x"),
            ("--scene", "bahnhof", "--shot", "shot"),
        ]:
            with self.subTest(args=args):
                self.cli("render", *args, success=False)

    def test_joined_passage_and_fractional_sample_boundaries(self):
        self.scene({"asset": "ort"}, duration=1)
        timeline = self.get("timeline.yml")
        timeline["timeline"].append(dict(timeline["timeline"][0], id="weiter"))
        self.put("timeline.yml", timeline)
        project = self.get()
        project["render"]["fps"] = 23.976
        self.put("cineyml.yml", project)
        self.cli("render", "--scene", "bahnhof")
        path = self.root / "output/film.section.mp4"
        self.assertEqual(streams(path)[0]["nb_read_frames"], "48")
        self.cli("render", "--range", "0.12", "0.76")
        expected = round(18 * 48000 / 23.976) - round(3 * 48000 / 23.976)
        self.assertEqual(streams(path)[1]["duration_ts"], expected)
        before = path.read_bytes()
        self.cli("render", "--range", "1", "0", success=False)
        self.assertEqual(before, path.read_bytes())

    def test_bahnhof_matches_full_preview_and_keeps_master(self):
        self.root = self.base / "Regie"
        recipe = Path(__file__).resolve().parents[1] / "example/regie.py"
        subprocess.run(
            [sys.executable, recipe, self.root],
            cwd=self.base,
            check=True,
            capture_output=True,
            timeout=80,
        )
        before = (self.root / MANIFEST).read_bytes()
        shots = json.loads(self.cli("storyboard", "--json"))["shots"]
        self.assertEqual([s["states"]["mara"]["state"] for s in shots], ["riss", "damals", "riss"])
        self.assertEqual(shots[1]["next"]["states"], {"mara": "riss"})
        self.assertEqual(shots[1]["previous"]["states"], {"mara": "riss"})
        self.assertEqual(shots[1]["states"]["mara"]["references"][0]["asset"], "mara-close")
        view = self.cli("storyboard", "--shot", "zurueck")
        for text in (
            "Kaltes Gegenlicht",
            "50 mm",
            "Kopf heben",
            "Augenhöhe",
            "Er kommt.",
            "Temporary audio",
            "Visual style",
            "Sound style",
            "mara-now",
        ):
            self.assertIn(text, view)
        out = self.root / "output"
        self.cli("storyboard", "--html")
        board = (out / "film.storyboard.html").read_text()
        self.assertEqual(board.count("data:image/jpeg;base64,"), 3)
        self.assertLess(board.index("gleis ·"), board.index("blick ·"))
        self.assertLess(board.index("blick ·"), board.index("zurueck ·"))
        self.cli("render")
        master = out / "film.mp4"
        final = master.read_bytes()
        self.cli("render", "--animatic")
        preview = out / "film.animatic.mp4"
        whole = preview.read_bytes()
        for option, name in (("--scene", "bahnhof"), ("--sequence", "nacht")):
            for index in ([], ["--passage", "0"], ["--passage", "3"], ["--passage", "x"]):
                error = self.cli("render", option, name, *index, success=False)
                self.assertIn("1 [0, 50)", error)
                self.assertIn("2 [85, 135)", error)
        self.cli("render", "--animatic", "--scene", "bahnhof", "--passage", "2", "--scale", "0.5")
        partial = out / "film.animatic.section.small.mp4"
        video, audio = streams(partial)
        self.assertEqual(
            (video["width"], video["height"], video["nb_read_frames"], audio["duration_ts"]),
            (320, 180, "50", 96000),
        )
        (log,) = out.glob("film.animatic.section.small.mp4.render-*.json")
        report = json.loads(log.read_bytes())
        self.assertEqual(report["window"]["first_sample"], 163200)
        self.assertEqual(report["window"]["end_sample"], 259200)
        expected = scan(preview, 320, 180)[85 * 640 :]
        actual = scan(partial, 320, 180)
        self.assertEqual(len(expected), len(actual))
        for i in range(50):
            start = i * 640
            diff = sum(
                abs(x - y)
                for x, y in zip(
                    expected[start : start + 640], actual[start : start + 640], strict=True
                )
            )
            self.assertLess(diff / 640, 3.0, i)
        self.assertNotEqual(actual[:640], actual[7 * 640 : 8 * 640])
        self.assertNotEqual(actual[16 * 640 : 17 * 640], actual[25 * 640 : 26 * 640])
        full = waveform(preview)
        part = waveform(partial)
        film = waveform(master)
        for samples, start in [(full, 3.4), (part, 0)]:
            self.assertGreater(magnitude(samples, start + 0.02, 660), 0.03)
            self.assertLess(magnitude(samples, start + 0.33, 880), 0.002)
            self.assertGreater(magnitude(samples, start + 0.4, 880), 0.08)
            self.assertLess(magnitude(samples, start + 0.4, 440), 0.002)
        self.assertGreater(magnitude(film, 3.8, 440), 0.08)
        self.assertLess(magnitude(film, 3.8, 880), 0.002)
        for args in [
            ("--sequence", "nacht", "--passage", "2"),
            ("--shot", "zurueck"),
            ("--range", "3.4", "5.4"),
        ]:
            self.cli("render", "--animatic", *args)
            section = scan(out / "film.animatic.section.mp4", 320, 180)
            self.assertLess(
                sum(abs(x - y) for x, y in zip(section, expected, strict=True)) / len(section), 3.0
            )
            self.assertEqual(streams(out / "film.animatic.section.mp4")[0]["nb_read_frames"], "50")
        self.cli("render", "--animatic", "--range", "3.72", "4.4", "--scale", "0.5")
        inside = scan(partial, 320, 180)
        self.assertLess(
            sum(abs(x - y) for x, y in zip(inside, expected[8 * 640 : 25 * 640], strict=True))
            / len(inside),
            3.0,
        )
        self.assertGreater(magnitude(waveform(partial), 0.08, 880), 0.08)
        self.assertEqual(master.read_bytes(), final)
        self.assertEqual(preview.read_bytes(), whole)
        self.cli("validate", "--full")
        self.assertEqual(self.git("status", "--short", "--", "output", "assets/media"), "")
        timeline = self.get("timeline.yml")
        a, b, c = timeline["timeline"]
        timeline["timeline"] = [b, a, c]
        self.put("timeline.yml", timeline)
        swapped = json.loads(self.cli("storyboard", "--json"))["shots"]
        self.assertEqual([s["id"] for s in swapped], ["blick", "gleis", "zurueck"])
        self.assertEqual([s["states"] for s in swapped], [shots[i]["states"] for i in [1, 0, 2]])
        timeline["timeline"][0]["states"]["mara"] = "nie"
        self.put("timeline.yml", timeline)
        self.assertIn("Unknown state", self.cli("validate", success=False))
        self.assertEqual((self.root / MANIFEST).read_bytes(), before)
