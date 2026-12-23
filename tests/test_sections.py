"""AK-45 und AK-46 vergleichen die unkomprimierten Bild- und Tonfolgen."""

import json
import shutil
from contextlib import redirect_stdout
from io import StringIO
from threading import Event
from unittest.mock import patch

from material import MaterialCase
from test_finishing import font_file
from test_render import streams

from cineyml.output import sections
from cineyml.output.render import render
from cineyml.project.data import ProjectError


class SectionTests(MaterialCase):
    def setUp(self):
        super().setUp()
        cfg = self.get()
        cfg["render"].update(width=128, height=72)
        self.put("cineyml.yml", cfg)
        self.timeline = []
        for key, duration in [("red", 1.2), ("blue", 1.6), ("green", 1.2)]:
            file = f"assets/media/{key}.png"
            self.picture(self.root / file, key)
            self.timeline.append(dict(id=key, source=file, scene="bahnhof", duration=duration))
        for shot in self.timeline[:2]:
            shot.update(transition=dict(type="crossfade", duration=0.4))
        self.timeline[1]["shake"] = dict(seed=42, fps=19, strength=3)
        self.audio(self.root / "assets/media/hit.wav")
        self.tail = dict(type="reverb", delay_ms=38, decay=0.4)
        self.finish = dict(grain=dict(seed=12, strength=4))
        self.doc = dict(
            timeline=self.timeline,
            finish=self.finish,
            tracks=dict(
                audio=[
                    dict(
                        id="cue",
                        group="effects",
                        clips=[dict(at=0.1, file="assets/media/hit.wav")],
                        effects=[self.tail],
                    )
                ]
            ),
        )
        self.film = self.root / "output/film.mp4"
        self.cache = self.root / "output/.cineyml-sections-v1"
        self.save()

    def save(self):
        self.put("timeline.yml", self.doc)

    def report(self):
        logs = list(self.film.parent.glob("film.mp4.render-*.json"))
        return json.loads(max(logs, key=lambda x: x.stat().st_mtime_ns).read_text())

    def build(self, *extra):
        self.save()
        self.cli("render", "--chunk-frames", "10", *extra)
        return [r["first_frame"] for r in self.report()["sections"] if not r["reused"]]

    def test_selective_and_exact(self):
        self.assertEqual(self.build("--verify-cache"), list(range(0, 80, 10)))
        self.assertTrue(self.report()["verified_serial"])
        self.assertEqual(streams(self.film)[0]["nb_read_frames"], "80")
        self.assertEqual(self.build("--jobs", "3"), [])
        self.timeline[1]["source"] = "assets/media/green.png"
        self.assertEqual(self.build("--jobs", "2", "--verify-cache"), [20, 30, 40, 50])
        self.tail["decay"] = 0.25
        self.assertEqual(self.build("--verify-cache"), [0, 10])
        self.cli("render", "--animatic", "--scale", "0.5", "--chunk-frames", "10")
        self.assertEqual(self.build(), [])

    def test_recover_and_reorder(self):
        self.cli("render")
        old = self.film.read_bytes()
        original = sections.lossless

        def abort(graph, window, folder):
            if window.first_frame == 30:
                raise KeyboardInterrupt()
            return original(graph, window, folder)

        with patch.object(sections, "lossless", abort), self.assertRaises(KeyboardInterrupt):
            render(str(self.root), chunk_frames=10)
        self.assertEqual(old, self.film.read_bytes())
        self.assertEqual(len(list(self.cache.glob("*/part.nut"))), 3)
        next(self.cache.glob("0-*/part.nut")).write_bytes(b"broken")
        next(self.cache.glob("10-*/part.json")).unlink()
        order = []
        ready = Event()

        def change_order(graph, window, folder):
            if window.first_frame == 0:
                self.assertTrue(ready.wait(15))
            r = original(graph, window, folder)
            order.append(window.first_frame)
            if window.first_frame == 10:
                ready.set()
            return r

        with patch.object(sections, "lossless", change_order), redirect_stdout(StringIO()):
            render(str(self.root), chunk_frames=10, jobs=3, verify_cache=True)
        self.assertNotEqual(order, sorted(order))
        report = self.report()
        self.assertEqual(
            [r["reason"] for r in report["sections"][:3]], ["damaged", "incomplete", "verified"]
        )
        self.assertTrue(report["verified_serial"])
        shutil.rmtree(self.cache)
        self.assertEqual(self.build("--jobs", "2", "--verify-cache"), list(range(0, 80, 10)))
        self.assertEqual(self.film.read_bytes(), old)

    def test_font_lut_and_tool_change(self):
        font = "assets/media/type.ttf"
        shutil.copyfile(font_file(), self.root / font)
        self.finish["titles"] = [dict(text="End", at=2.8, duration=0.4, font=font)]
        lut = "assets/media/look.cube"
        (self.root / lut).write_text("LUT_3D_SIZE 2\n" + "0 0 1\n" * 8)
        self.finish["look"] = dict(lut=dict(file=lut, input="bt709", output="bt709"))
        self.build("--jobs", "3")
        (self.root / "assets/media/unused.ttf").write_bytes(b"unused")
        self.assertEqual(self.build(), [])
        shutil.copyfile(font_file().with_name("DejaVuSans-Bold.ttf"), self.root / font)
        self.assertEqual(self.build("--verify-cache"), [70])
        (self.root / lut).write_text("LUT_3D_SIZE 2\n" + "0 1 0\n" * 8)
        self.assertEqual(len(self.build("--jobs", "3")), 8)
        with (
            patch("cineyml.output.report.version", return_value="next"),
            redirect_stdout(StringIO()),
        ):
            render(str(self.root), chunk_frames=10, jobs=3)
        self.assertEqual({r["reason"] for r in self.report()["sections"]}, {"changed tools"})

    def test_control_reports_location_and_bad_options(self):
        for flag, num in [("--jobs", "0"), ("--chunk-frames", "0"), ("--jobs", "33")]:
            self.cli("render", flag, num, success=False)
        for suffix, size, word in [("yuv", 6, "Bild"), ("pcm", 8, "Sample")]:
            (self.base / f"original.{suffix}").write_bytes(bytes(size * 2))
            (self.base / f"joined.{suffix}").write_bytes(bytes(size * 2 - 1) + b"x")
            with self.assertRaisesRegex(ProjectError, word + " 41"):
                sections.compare(self.base, suffix, size, 2, 40, word)
        outside = self.base / "work"
        outside.mkdir()
        self.cache.parent.mkdir(exist_ok=True)
        self.cache.symlink_to(outside)
        self.cli("render", "--cache", success=False)
        self.assertEqual(list(outside.iterdir()), [])
