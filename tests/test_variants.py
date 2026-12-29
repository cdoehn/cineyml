"""Small real FFmpeg edits. The left edge is red and the right edge is blue."""

import json
import os
import subprocess
import unittest
from contextlib import chdir, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import test_portable as helper
from test_portable import read, save, streams


def pixels(path, w, h):
    data = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    )
    size = w * h * 3
    assert len(data) % size == 0
    return [data[i : i + size] for i in range(0, len(data), size)]


def middle(frame, w, h):
    index = 3 * ((h // 2) * w + w // 2)
    return list(frame[index : index + 3])


class Formats(unittest.TestCase):
    setUp = helper.Portable.setUp
    cli = helper.Portable.cli
    data = helper.Portable.data
    video = helper.Portable.video

    def fixture(self):
        for name, size, color in [("edge", "256x128", "red"), ("tall", "90x160", "lime")]:
            for ext in ("mp4", "png"):
                path = "../" + name + "." + ext
                video = ext == "mp4"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color={color}:size={size}:r=24:d=1"
                        + (
                            ",drawbox=x=128:y=0:w=128:h=128:color=blue:t=fill"
                            if name == "edge"
                            else ""
                        ),
                        *(
                            ["-f", "lavfi", "-i", "sine=frequency=330:d=1", "-c:v", "libx264"]
                            if video
                            else ["-frames:v", "1"]
                        ),
                        path,
                    ],
                    check=True,
                )
                self.cli(f"media import {path} --id {name}{ext}")
        a = dict(
            id="start",
            scene="s",
            beats=["b"],
            duration=0.25,
            source=dict(media="edgepng"),
            events={"in": 0},
        )
        v = dict(id="run", scene="s", beats=["b"], source=dict(media="edgemp4"), video_audio=True)
        other = dict(a, id="panel", events={"end": dict(frame=5)})
        save(
            "timeline.yml",
            dict(timeline=[a, dict(v, occurrence="one"), other, dict(v, occurrence="two")]),
        )
        self.cli("variant add wide --width 256 --height 144")
        self.cli("variant add phone --width 90 --height 160")
        self.cli("variant frame phone --shot start --rect 0,0,72,128 --units pixels")
        self.cli("variant frame phone --shot run --focus 0,0.5")
        self.cli(
            "variant frame phone --shot run --focus 1,0.5 --at 23f --zoom 1.2 --easing ease_in_out"
        )
        for key, mid in [("--shot panel", "tallpng"), ("--occurrence two", "tallmp4")]:
            self.cli(f"variant source phone {key} --media {mid}")
            self.cli("variant approve phone " + key)

    def test_composition(self):
        self.fixture()
        self.cli("validate --full")
        self.cli("variant add square --width 96 --height 96 --fit contain --background 223344")
        self.assertEqual(len(self.data("variant list")["variants"]), 3)
        dry = self.data("render --all-variants --dry-run")["outputs"]
        self.assertTrue(all(not Path(r["target"]).exists() for r in dry))
        wide, phone, square = self.data("render --all-variants")["outputs"]
        self.assertEqual(wide["samples"], phone["samples"])
        self.assertEqual(wide["frames"], square["frames"])
        self.assertEqual(
            streams(wide["target"]).splitlines()[1], streams(phone["target"]).splitlines()[1]
        )
        values = [middle(f, 90, 160) for f in pixels(phone["target"], 90, 160)]
        self.assertEqual(len(values), 60)
        for i, k in ((0, 0), (6, 0), (29, 2), (30, 1), (36, 1)):
            self.assertGreater(
                values[i][k] - max(c for j, c in enumerate(values[i]) if j != k),
                190,
                (i, values[i]),
            )
        self.assertTrue(self.data("inspect output --variant phone")["verified"])
        self.assertGreater(self.data("cache analysis stats")["entries"], 0)
        dry_clear = self.data("cache analysis clear --media edgepng --dry-run")
        self.assertGreater(dry_clear["removed"], 0)
        self.assertEqual(
            self.data("cache analysis clear --media edgepng")["removed"], dry_clear["removed"]
        )
        self.assertEqual(self.data("cache analysis clear --media edgepng")["removed"], 0)
        self.assertGreater(self.data("cache analysis prune --max-size 0B --dry-run")["removed"], 0)
        self.cli("cache analysis clear --media unknown", fail=True)
        self.cli("cache analysis prune --max-size huge", fail=True)
        part = self.data("render --variant phone --shot one --cache")
        sample = [middle(f, 90, 160) for f in pixels(part["target"], 90, 160)]
        self.assertEqual(len(sample), 24)
        self.assertEqual([x.index(max(x)) for x in sample], [x.index(max(x)) for x in values[6:30]])
        expected = [streams(r["target"]) for r in (wide, phone, square)]
        compare = self.data("variant compare --shot one --variants wide,phone --frame 21 --guides")
        self.assertIn("image/png", Path(compare["output"]).read_text())
        self.cli("cut approve main")
        self.cli("render --approved main --variant phone")
        self.cli("package create ../cuts.zip")
        info = self.data("variant show phone --resolved")
        with patch.dict(
            os.environ, HOME=str(self.base / "other"), XDG_CONFIG_HOME=str(self.base / "fresh")
        ):
            Path.home().mkdir()
            self.cli("server setup restored")
            self.cli("package import ../cuts.zip --to ../new")
            with chdir("../new"):
                self.assertEqual(self.data("variant show phone --resolved"), info)
                again = self.data("render --all-variants")["outputs"]
                self.assertEqual([streams(r["target"]) for r in again], expected)

    def test_history(self):
        self.video(True)
        self.cli("variant add tall --width 72 --height 128 --default")
        show = "variant show tall --resolved"
        self.cli("variant frame tall --shot view --focus 0.9,0.5")
        first = self.data(show)["shots"]
        self.cli("variant source tall --shot view --asset shot")
        self.assertEqual(self.data(show)["shots"], first)
        self.assertEqual(self.data(show + " --draft")["shots"][0]["framing"]["mode"], "alternate")
        self.cli("variant approve tall --shot view")
        self.cli("variant frame tall --shot view --focus 0.4,0.4 --alternate")
        self.cli("variant select tall --shot view --revision 1")
        self.cli("variant reset tall --shot view --inherit-source")
        self.assertEqual(self.data(show)["shots"], first)
        for line in (
            "variant frame tall --shot stale --focus 0,0",
            "variant add animatic --width 48 --height 48",
            "variant add bad --width 31 --height 16",
            "variant frame tall --shot view --focus 0,0 --at 24f",
            "variant frame tall --shot view --focus 0,0 --at 00:00:00:10",
            "variant source tall --shot view --media missing",
            "variant source tall --shot view --media take --start 0.5",
        ):
            self.cli(line, fail=True)
        self.cli("variant source tall --shot view --media take --start 0.5 --policy hold")
        self.cli("render --animatic")
        self.cli("variant add wide --width 160 --height 90")
        path = Path(self.data("render --variant wide --dry-run")["target"])
        path.parent.mkdir(exist_ok=True)
        path.write_text("protected")
        with (
            redirect_stdout(StringIO()) as capture,
            patch.dict(os.environ, CINEYML_TEST_TOKEN=path.name),
        ):
            self.assertEqual(helper.main(["render", "--all-variants", "--json"]), 1)
        good, bad = json.loads(capture.getvalue())["outputs"]
        self.assertTrue(good["ok"])
        self.assertTrue(Path(good["target"]).is_file())
        self.assertFalse(bad["ok"])
        self.assertIn("[redacted]", bad["error"])
        self.assertNotIn(path.name, bad["error"])
        self.assertEqual(path.read_text(), "protected")

    def test_shared_format_audio_and_titles(self):
        from fractions import Fraction

        self.fixture()
        self.cli("media import /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf --id font")
        seq = read("timeline.yml")
        card = dict(id="intro", text="A B", font="font", at=0, duration=0.25, size=14)
        seq["finish"] = dict(titles=[card], subtitles=dict(en=[card.copy()]))
        save("timeline.yml", seq)
        save("other.yml", dict(timeline=[seq["timeline"][0]]))
        doc = read("cineyml.yml")
        doc.update(cuts=dict(another=dict(timeline="other.yml", output="output/other.mp4")))
        phone = doc["variants"]["phone"]
        phone.update(titles=dict(intro=dict(text="A\nB")), subtitles=dict(en=dict(size=10)))
        phone["shots"]["start"]["source"] = dict(media="tallmp4")
        phone["occurrences"]["one"] = dict(source=dict(media="tallpng"))
        save("cineyml.yml", doc)
        self.cli("validate --full")
        self.cli("render --cut another --variant phone")
        a, b = self.data("render --all-variants --subtitles en")["outputs"]
        self.assertEqual(streams(a["target"]).splitlines()[1], streams(b["target"]).splitlines()[1])
        self.assertEqual(Fraction(b["frames"], 24), Fraction(5, 2))
        self.assertTrue(self.data("review --variants wide,phone")["samples"])
        self.cli("review --cuts main,another --variant phone", fail=True)
        self.cli("cut approve main")
        d = self.data("deliver create main --variant phone --bake")
        self.assertEqual(d["report"]["variant"], "phone")
        self.assertEqual(d["report"]["profile"]["width"], 90)
        self.cli("deliver check " + d["directory"])
