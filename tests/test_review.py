"""Frame comparisons use complete local renders, never provider jobs."""

import json
import subprocess
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from io import StringIO
from pathlib import Path

import test_variants as helper
from test_portable import read, save

from cineyml.cli import main
from cineyml.review import sample_grid


class Review(unittest.TestCase):
    setUp = helper.Formats.setUp
    cli = helper.Formats.cli
    data = helper.Formats.data
    fixture = helper.Formats.fixture
    video = helper.Formats.video

    def failure(self, *args):
        buf = StringIO()
        with redirect_stdout(buf), redirect_stderr(StringIO()):
            self.assertEqual(main(["review", *args, "--json"]), 1)
        return json.loads(buf.getvalue())["diagnostics"][0]["code"]

    def test_limit_overlay_event_and_single_frame(self):
        self.fixture()
        doc = read("timeline.yml")
        shots = doc["timeline"]
        shots[0]["transition"] = dict(type="crossfade", duration=dict(frame=3))
        shots.append(
            dict(
                id="blink",
                scene="s",
                beats=["b"],
                source=dict(media="edgepng"),
                duration=dict(frame=1),
                events={"shut": 0, "slam": 0},
            )
        )
        doc["tracks"] = dict(
            video=[dict(id="bug", media="edgepng", width=42, height=14, at=0, duration=1)]
        )
        save("timeline.yml", doc)
        config = read("cineyml.yml")
        config["variants"]["phone"].update(
            safe_area=dict(right=0.1), overlays=dict(bug=dict(anchor="bottom_right"))
        )
        save("cineyml.yml", config)
        outputs = self.data("render --all-variants --animatic")["outputs"]
        cmd = "review --variants wide,phone --animatic "
        paired = self.data(
            cmd
            + "--events all --html --layout mobile --guides --originals --frames-dir output/pairs"
        )
        self.assertFalse(paired["diagnostics"])
        html = Path(paired["html"]).read_text()
        plan = json.loads(html.split('id="plan">')[1].split("</script>")[0])
        self.assertEqual(paired, plan)
        self.assertIn("image/jpeg", html)
        self.assertNotIn("https:", html)
        self.assertEqual(paired["total"] * 2, len(paired["artifacts"]))
        self.assertTrue(any(len(s["views"][0]["active"]) == 2 for s in paired["samples"]))
        for row in paired["samples"]:
            self.assertEqual(row["views"][0]["frame"], row["views"][1]["frame"])
        one = paired["samples"][-1]
        self.assertEqual(one["frame"], 57)
        self.assertEqual(len([r for r in one["reasons"] if r["occurrence"] == "blink"]), 6)
        artifact = one["views"][1]["artifact"]
        jpg = Path(paired["artifacts"][artifact]["path"])
        actual = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                outputs[1]["target"],
                "-vf",
                "trim=start_frame=57",
                "-frames:v",
                "1",
                "-threads",
                "2",
                "-q:v",
                "2",
                "-c:v",
                "mjpeg",
                "-f",
                "image2pipe",
                "-",
            ]
        )
        self.assertEqual(
            actual, jpg.read_bytes(), "Last decoded frame differs from the selected output frame."
        )
        pair = self.data(cmd + "--event shut --offsets=-1,0,1")
        self.assertEqual([s["frame"] for s in pair["samples"]], [56, 57])
        self.assertEqual(pair["clipped_offsets"], 1)
        self.assertEqual(self.data(cmd + "--limit 1")["omitted"], 11)
        self.assertEqual(self.data(cmd + "--shot blink")["total"], 1)
        self.cli(cmd + "--event missing", fail=True)
        self.cli(cmd + "--frames-dir output/pairs", fail=True)
        self.cli(cmd + "--html --output ../bad.html", fail=True)
        self.cli("variant frame phone --shot start --focus 1,0.5")
        self.assertEqual(self.failure("--variants", "wide,phone", "--animatic"), "EDIT_STALE")
        self.assertEqual(
            self.data("review --variant wide --animatic")["outputs"][0]["edit"], "current"
        )

    def test_single_file_receipt(self):
        self.video()
        out = Path(self.data("render")["target"])
        self.assertEqual(self.data("review --range 0f 1f")["total"], 1)
        self.assertEqual(self.failure("--animatic"), "OUTPUT_UNAVAILABLE")
        doc = read("timeline.yml")
        doc["timeline"][0]["duration"] = 0.5
        save("timeline.yml", doc)
        self.assertEqual(self.failure(), "EDIT_STALE")
        with out.open("ab") as f:
            f.write(b"x")
        self.assertEqual(self.failure(), "OUTPUT_UNAVAILABLE")

    def test_fractional_mapping(self):
        args = Namespace(
            shot=None,
            passage=None,
            sequence=None,
            scene=None,
            interval=None,
            samples=None,
            event=None,
            events=None,
            offsets=None,
            limit=20,
        )
        a = dict(
            shots=[
                dict(first=0, end=25, shot="a", occurrence="x", scene="q", source={}, framing=None)
            ],
            fps="24000/1001",
            frames=25,
            markers=[],
        )
        b = dict(a, fps="30000/1001", frames=31)
        result = sample_grid(args, [a, b])
        self.assertEqual(result["samples"][-1]["views"][1]["frame"], 30)
        b["fps"] = "24"
        result = sample_grid(args, [a, b])
        self.assertEqual(Fraction(result["samples"][-1]["views"][1]["delta"]), Fraction(-1, 1000))
